"""An offline provider. Its only study inputs are the messages and output schema."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from study_common import coder_common as common
from study_common.coder_common import sha256_json
from . import prompt_layout, response_repair, study_contract
from study_common.coder_stage_io import artifact, records, write_record


def fictional_reply(request: dict, seed: int, scenario: str) -> dict:
    if request.get("data_origin") != "synthetic":
        raise ValueError("The offline generator requires explicitly synthetic input")
    system, user = (message["content"] for message in request["messages"])
    target_text = prompt_layout.marked(user, "target_text")
    # With the examples factor on, every code in the prompt shows its example.
    example = prompt_layout.example_caption_start() in system
    result = {}
    for key in request["schema"]["required"]:
        fields = request["schema"]["properties"][key]["properties"]
        options = fields[study_contract.ANSWER_FIELD]["enum"]
        h = int(sha256_json([seed, target_text, key])[:12], 16)
        # A stable baseline for this text and question. The positive control plants
        # response changes, with no access to the ratings it will later be scored against.
        answer = options[h % (len(options) - 1)]
        if scenario == "planted" and example and h % 5 == 0:
            answer = options[0]
        if scenario == "planted" and "quote" in fields and h % 11 == 0:
            answer = options[-1]
        values = {}
        if "quote" in fields:
            values["quote"] = (target_text if h % 4 == 0 else "no passage")
        if "reasoning" in fields:
            values["reasoning"] = "Simulated explanation of the selected category."
        values[study_contract.ANSWER_FIELD] = answer
        result[key] = values
    return result


def _ordered_json(value) -> str:
    # Field order is visible to the provider and part of the quote/reasoning manipulation.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _generator_fingerprint() -> str:
    # A changed checker or retry limit can change the accepted response and its history.
    return sha256_json([
        common.sha256_bytes(Path(__file__).read_bytes()),
        common.sha256_bytes(Path(common.__file__).read_bytes()),
        common.sha256_bytes(Path(study_contract.__file__).read_bytes()),
        common.sha256_bytes(Path(response_repair.__file__).read_bytes()),
        common.sha256_bytes(Path(prompt_layout.__file__).read_bytes()),
        common.sha256_bytes(prompt_layout.PARTS_FILE.read_bytes()),
        list(sys.version_info[:3]),
    ])


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("A JSON object in the response contains duplicate fields")
    return result


def _answer_request(request: dict, seed: int, scenario: str, max_retries: int, repair_before_retry: bool) -> dict:
    """Apply the selected formatting policy to each unsuccessful reply, including the first and last."""
    schema = request["schema"]
    contract = study_contract.Request(request["id"], tuple(schema["required"]), request["messages"], schema)
    failed_attempts = []
    repair = None
    max_attempts = 1 + max_retries
    for attempt in range(1, max_attempts + 1):
        raw_response = fictional_reply(request, seed, scenario)
        try:
            response = (json.loads(raw_response, object_pairs_hook=_unique_fields)
                        if isinstance(raw_response, str) else raw_response)
            study_contract.decode_response(contract, response)
        except (ValueError, RecursionError) as exc:
            # Snapshot the returned object before the next call can mutate it. Reject
            # values that JSON cannot represent without changing the object.
            snapshot = json.loads(_ordered_json(raw_response))
            if snapshot != raw_response:
                raise TypeError("The failed response cannot be archived losslessly as JSON") from exc
            record = {"attempt": attempt, "reason": str(exc), "raw_response": snapshot}
            recovered = response_repair.repair_response(contract, snapshot) if repair_before_retry else None
            if recovered is not None:
                response, operations = recovered
                repair = {**record, "operations": operations}
                break
            failed_attempts.append(record)
            continue
        break
    else:
        response = None
    return {"response_status": "valid" if response is not None else study_contract.RESPONSE_FAILURE,
            "attempts": attempt, "failure_reasons": [failure["reason"] for failure in failed_attempts],
            "failed_attempts": failed_attempts, "repair": repair, "response": response}


def _index_previous(db: sqlite3.Connection, archive: Path, run: dict) -> None:
    db.execute("CREATE TABLE previous (id TEXT PRIMARY KEY, request_hash TEXT, outcome TEXT) WITHOUT ROWID")
    if not archive.is_file():
        return
    for record in records(archive):
        if set(record) == {"id", "response"}:
            # A simulator archive record without origin, settings or input digest
            # can never authorize reusing a response for a new synthetic request.
            continue
        if record.get("data_origin") != "synthetic":
            raise ValueError("Expected an explicitly synthetic previous response archive")
        if any(type(record.get(field)) is not type(value) or record[field] != value for field, value in run.items()):
            continue
        outcome = {name: record[name] for name in (
            "response_status", "attempts", "failure_reasons", "failed_attempts", "repair", "response",
        )}
        encoded = _ordered_json(outcome)
        if (common.sha256_text(encoded) != record["outcome_sha256"]
                or common.sha256_text(_ordered_json(outcome["response"])) != record["response_sha256"]):
            raise ValueError(f"Changed cached response for request {record['id']}")
        try:
            db.execute("INSERT INTO previous VALUES (?, ?, ?)", (record["id"], record["request_sha256"], encoded))
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Duplicate cached request {record['id']}") from exc


def generate(prompts: Path, output: Path, seed: int, scenario: str, *,
             max_retries: int | None = None, repair_before_retry: bool | None = None) -> dict[str, int]:
    """Reuse matched synthetic replies from the preceding archive; publish only a complete ordered run."""
    if type(seed) is not int or scenario not in {"null", "planted"}:
        raise ValueError("Expected an integer seed and a supported synthetic scenario")
    if prompts.resolve() == output.resolve():
        raise ValueError("Use separate paths for requests and responses")
    max_retries = study_contract.response_max_retries(max_retries)
    repair_before_retry = response_repair.repair_before_retry(repair_before_retry)
    run = {"data_origin": "synthetic", "seed": seed, "scenario": scenario,
           "max_retries": max_retries, "repair_before_retry": repair_before_retry,
           "generator_sha256": _generator_fingerprint()}
    reused = generated = 0
    with TemporaryDirectory(prefix="ai-coder-answers-") as directory:
        with closing(sqlite3.connect(Path(directory) / "prior.sqlite")) as db:
            _index_previous(db, output, run)
            db.execute("CREATE TABLE seen (id TEXT PRIMARY KEY) WITHOUT ROWID")
            with artifact(output) as out:
                for request in records(prompts):
                    if request.get("data_origin") != "synthetic":
                        raise ValueError("The offline generator requires explicitly synthetic input")
                    key = request["id"]
                    if not isinstance(key, str) or not key:
                        raise ValueError("Missing synthetic request id")
                    try:
                        db.execute("INSERT INTO seen VALUES (?)", (key,))
                    except sqlite3.IntegrityError as exc:
                        raise ValueError(f"Duplicate synthetic request {key}") from exc
                    request_hash = common.sha256_text(_ordered_json([request["messages"], request["schema"]]))
                    prior = db.execute(
                        "SELECT outcome FROM previous WHERE id = ? AND request_hash = ?", (key, request_hash),
                    ).fetchone()
                    if prior is None:
                        outcome = _answer_request(request, seed, scenario, max_retries, repair_before_retry)
                        generated += 1
                    else:
                        outcome = json.loads(prior[0])
                        reused += 1
                    write_record(out, {
                        "id": key, **run, "request_sha256": request_hash,
                        "response_sha256": common.sha256_text(_ordered_json(outcome["response"])),
                        "outcome_sha256": common.sha256_text(_ordered_json(outcome)), **outcome,
                    })
                if generated + reused == 0:
                    raise ValueError("Empty synthetic request archive")
    return {"generated": generated, "reused": reused}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prompts", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("seed", type=int)
    p.add_argument("scenario", choices=["null", "planted"])
    p.add_argument("--max-retries", type=int, help="Formatting retries after the first attempt")
    p.add_argument("--repair-before-retry", action=argparse.BooleanOptionalAction, default=None,
                   help="Try deterministic formatting repair on every invalid reply before using another attempt")
    args = p.parse_args()
    counts = generate(args.prompts, args.output, args.seed, args.scenario, max_retries=args.max_retries,
                      repair_before_retry=args.repair_before_retry)
    print(f"Generated {counts['generated']} synthetic replies and reused {counts['reused']}.")
