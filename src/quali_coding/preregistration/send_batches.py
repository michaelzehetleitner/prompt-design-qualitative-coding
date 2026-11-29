"""Send the study's requests through the shared Batch code (study_common.llm_batch) and keep every answer.

Run by hand, never by the pipeline. Without ``--send`` nothing leaves this computer: the command checks every
request, builds it as the shared code will send it, and prints the number of requests, their bytes and the most
they can cost. With ``--send`` it sends them, with a spending limit kept in its own cost record (ledger), and
writes one result per request.

Three runs:

- ``pilot``: the pilot, on invented ("synthetic") requests only.
- ``test``: the paid test, the first pilot requests (``--first``) with its own cost record and results file; invented
  requests only.
- ``main``: the prompt files of all four datasets, in the pipeline's order (goemotions, civic, persuasion,
  quali_trends), from ``data/preregistration/<Data-Origin>/<dataset>/requests.jsonl.gz``. Every request's
  ``data_origin`` must equal the Data-Origin setting. Real requests go out only while the release gate
  (Preregistration-Published) is set and Data-Origin is real; invented requests are a rehearsal. The answer cap
  and the requests per upload file are fixed settings (Main-Answer-Token-Cap, Main-Requests-Per-Upload-File; no
  pilot is sent for them); the bytes per upload file come from the datasets' batch layouts, which must agree with
  each other, with these settings and with the prompt files. All four datasets go out together, in one cost
  record with one spending limit (``main/ledger.sqlite``); the shared code fills the upload files in dataset
  order, so the file at a dataset boundary holds requests of two datasets. One results file per dataset
  (``main/<dataset>-results.jsonl``), in the order of its prompt file, in the pilot's record format plus
  ``dataset``.

Expected stops (the study's refusals, and the shared code's sanitized provider stops such as a spending limit
reached) print one line on stderr and exit with status 1; batches still running at the provider exit with status 3.

The API key: OPENAI_API_KEY in the environment, else the Belegwerk data
folder's credentials/openai.env ($BELEGWERK_DATA, else ~/Belegwerk-Daten); read by path, never shown or executed.

Unusable answers go through the shared retry helper with the study's rule: an answer is checked against the
request's schema; if it fails, the deterministic repair is tried first (Repair-Before-Retry), and only then is the
request sent again, at most Response-Max-Retries times. Requests the provider did not run are resent by the shared
code (Not-Run-Max-Resends); those resends are counted apart from the answer retries. A request the provider still
did not run after them is final in the batch run and recorded as not run (status ``provider_failure``). The main
run lists those requests per dataset at the end, with what sending them one at a time without the Batch API would
cost at the normal price, and says how to continue. Running a command again with the same cost record collects open
batches and sends nothing twice.

Without the Batch API, as a separate explicit step (``main --direct``): only the requests the provider did not run in the batch
run; answer retries of requests answered in batches stay in batches. Without ``--send``, their list per dataset and
the cost estimate (from the results files). With ``--send --limit-usd``, they are sent one at a time through the
shared synchronous client (the identical request body, at the normal price), with the main run's model, effort,
answer cap, message check and answer format, in their own cost record (``main/direct-ledger.sqlite``) with its own
spending limit. The study's answer rule applies to them as to all requests, and their answer retries go without
batch too. Their attempts follow the batch attempts in the results files; every attempt says ``via`` "batch" or
"direct"; status, response and repair show the final outcome. The main run reads the direct cost record when it
writes the results files, so running either command again sends nothing twice and loses no answer. A call without
batch that fails at the provider is recorded as a failed attempt and stops sending; the shared cost record never
sends that exact attempt again, so running the command again sends only the requests not tried yet.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys

from quali_coding.paths import DATA_DIR, ROOT
from quali_coding.providers.batch_format import BATCH_ENDPOINT, BatchLines, KnownMessages, batch_item, \
    messages_digest, study_client
from study_common.coder_stage_io import artifact, records, write_record
from study_common.llm.credentials import workspace_credential_file
from . import prompt_hashes, response_repair, study_contract
from .collection_policy import DATA_ORIGIN_FIELD, RELEASE_GATE_FIELD, data_origin, integer_setting, release_gate, \
    setting

PREREGISTRATION_DIR = DATA_DIR / "preregistration"
PILOT_REQUESTS = PREREGISTRATION_DIR / "synthetic" / "pilot" / "luna-requests.jsonl"
PILOT_RESULTS = PREREGISTRATION_DIR / "pilot" / "luna-results.jsonl"
PILOT_LEDGER = PREREGISTRATION_DIR / "pilot" / "ledger.sqlite"
# The paid test sends the first pilot requests with its own cost record and results, so the real pilot starts
# fresh: its spending limit is still unset, and test answers on unfinished wording never reach the calibration.
TEST_RESULTS = PREREGISTRATION_DIR / "pilot" / "paid-test-results.jsonl"
TEST_LEDGER = PREREGISTRATION_DIR / "pilot" / "paid-test-ledger.sqlite"
RUN_FILES = {"pilot": (PILOT_RESULTS, PILOT_LEDGER), "test": (TEST_RESULTS, TEST_LEDGER)}
# The main run: the pipeline's datasets in its order, named as their folders. The pilot always runs on invented
# data; the main run's sizes do not depend on it.
MAIN_RUN = "main"
MAIN_DATASETS = ("goemotions", "civic", "persuasion", "quali_trends")
# The registered freeze value of the prompts per dataset (prompt_hashes.py), named as the folders above. Fixed to the
# repository, not to --folder: a run on real data is checked against the registered file only.
PROMPT_FREEZE_FILE = ROOT / "preregistration" / "prompt_hashes.csv"
# Requests the provider did not run in the batch run, sent without the Batch API as a separate step: their
# own cost record beside the main run's, their own attempt labels in it, and the shared client's longest wait.
DIRECT = "one request at a time, without the Batch API, at the normal price"
DIRECT_LEDGER_NAME = "direct-ledger.sqlite"
DIRECT_LABEL = "direct"
DIRECT_TIMEOUT_SECONDS = 60  # the most the shared synchronous client allows (its default is 45)
NANODOLLARS_PER_DOLLAR = 1_000_000_000


def key_source(credential_file: Path) -> str:
    """Where the API key would come from, for the dry run; the key itself is never shown."""
    from study_common.llm.credentials import load_api_key
    from study_common.llm.errors import ProviderError

    if os.environ.get("OPENAI_API_KEY"):
        return "environment variable OPENAI_API_KEY"
    try:
        load_api_key(credential_file)
    except ProviderError:
        return f"none found (no OPENAI_API_KEY in the environment or in {credential_file})"
    return f"file {credential_file}"


def logical_setting(field: str) -> bool:
    value = setting(field)
    if value not in {"TRUE", "FALSE"}:
        raise ValueError(f"Expected TRUE or FALSE for {field}: {value!r}")
    return value == "TRUE"


def study_settings() -> dict:
    """The sending settings, from the settings file R and Python share (R/collection_policy.dcf)."""
    return {"model": setting("Study-Model"), "reasoning_effort": setting("Study-Reasoning-Effort"),
            "pilot_answer_token_cap": integer_setting("Pilot-Answer-Token-Cap"),
            "main_answer_token_cap": integer_setting("Main-Answer-Token-Cap"),
            "main_requests_per_upload_file": integer_setting("Main-Requests-Per-Upload-File"),
            "max_retries": study_contract.response_max_retries(None),
            "repair_before_retry": response_repair.repair_before_retry(None),
            "not_run_max_resends": integer_setting("Not-Run-Max-Resends"),
            "delete_files_at_provider": logical_setting("Delete-Files-At-Provider")}


def _checked_requests(rows, check_origin, source, digests: set) -> list[dict]:
    """Requests with unique, nonempty ids, each origin checked, and no message list twice among ``digests``."""
    requests, ids = [], set()
    for request in rows:
        key = request.get("id")
        if not isinstance(key, str) or not key or key in ids:
            raise ValueError("Each request needs a unique, nonempty id")
        check_origin(key, request.get("data_origin"))
        digest = messages_digest(request["messages"])
        if digest in digests:
            # The shared code sends each distinct request once; two IDs could not get separate answers.
            raise ValueError(f"Request {key} repeats the messages of another request")
        ids.add(key)
        digests.add(digest)
        requests.append(request)
    if not requests:
        raise ValueError(f"No requests in {source}")
    return requests


def _invented_only(key, origin) -> None:
    if origin != "synthetic":
        raise ValueError(f"Request {key} is not marked as invented data: the pilot and the paid test send invented "
                         f"data only. Real data go out only in the main run, once the release gate "
                         f"({RELEASE_GATE_FIELD}) is set and {DATA_ORIGIN_FIELD} is real")


def read_requests(path: Path) -> list[dict]:
    """The pilot file: one study request per line, uncompressed. Only invented requests, each message list once."""
    with path.open(encoding="utf-8") as stream:
        return _checked_requests((json.loads(line) for line in stream), _invented_only, path, set())


def read_main_requests(folder: Path, origin: str, gate: dict | None) -> dict[str, list[dict]]:
    """The main run's prompt files, ``<folder>/<dataset>/requests.jsonl.gz``, per dataset in the pipeline's order.

    ``origin`` is the Data-Origin setting and ``gate`` the release gate (None while it is off). A real request is
    refused while the gate is off; every request's origin must equal the setting. No message list may appear twice
    in the whole run, since all datasets go out together."""
    def check_origin(key, marked):
        if marked == "real" and gate is None:
            raise ValueError(f"Request {key} holds real data, but the release gate is off: {RELEASE_GATE_FIELD} is "
                             "empty in the collection policy. Real data go out only after the preregistration "
                             "is published")
        if marked != origin:
            raise ValueError(f"Request {key} is marked as {marked!r} data, but {DATA_ORIGIN_FIELD} is {origin}")

    digests = set()
    return {dataset: _checked_requests(records(folder / dataset / "requests.jsonl.gz"), check_origin,
                                       folder / dataset / "requests.jsonl.gz", digests)
            for dataset in MAIN_DATASETS}


def check_registered_prompts(by_dataset: dict[str, list[dict]], path: Path) -> None:
    """Real data: each dataset's request ids must give its registered freeze value in ``path`` (prompt_hashes.py),
    the number of requests and the SHA-256 over their ids. A request file written again by hand or restored by a
    sync tool after the pipeline wrote it is refused here, before anything is laid out or sent."""
    for dataset in MAIN_DATASETS:
        redo = (f"The request files of {dataset} differ from the registered prompts in {path}; write them again "
                "with the pipeline")
        try:
            expected = prompt_hashes.registered(path, dataset)
        except (OSError, ValueError) as error:
            raise ValueError(f"{redo} ({error})") from None
        found = prompt_hashes.freeze_value(request["id"] for request in by_dataset[dataset])
        if found != expected:
            raise ValueError(f"{redo}: expected {expected[0]} requests with SHA-256 {expected[1]}, found {found[0]} "
                             f"requests with SHA-256 {found[1]}")


def _json_file(path: Path, what: str) -> dict:
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        raise ValueError(f"No {what} at {path}") from None


def _positive(value, what: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{what} must be a positive whole number: {value!r}")
    return value


def main_sizing(folder: Path, by_dataset: dict[str, list[dict]], settings: dict) -> dict:
    """The main run's sizes: answer cap and requests per upload file from the settings (Main-Answer-Token-Cap,
    Main-Requests-Per-Upload-File), bytes per upload file from the datasets' batch layouts
    (``<folder>/<dataset>/batch-layout.json``). Each layout must have been made for the model, effort, endpoint,
    answer cap and requests per upload file that are sent, and count the requests of its prompt file; all layouts
    must give the same bytes per upload file."""
    cap = _positive(settings["main_answer_token_cap"], "Main-Answer-Token-Cap")
    per_file = _positive(settings["main_requests_per_upload_file"], "Main-Requests-Per-Upload-File")
    sent = {"model": settings["model"], "reasoning_effort": settings["reasoning_effort"], "endpoint": BATCH_ENDPOINT,
            "answer_token_cap": cap, "requests_per_upload_file": per_file}
    upload_limits = {}
    for dataset in MAIN_DATASETS:
        path = folder / dataset / "batch-layout.json"
        layout = _json_file(path, f"batch layout of {dataset}")
        for field, value in sent.items():
            if layout.get(field) != value:
                raise ValueError(f"The batch layout of {dataset} has {field} {layout.get(field)!r}; "
                                 f"the main run sends {value!r}")
        if layout.get("requests") != len(by_dataset[dataset]):
            raise ValueError(f"The batch layout of {dataset} counts {layout.get('requests')!r} requests; its prompt "
                             f"file holds {len(by_dataset[dataset])}")
        upload_limits[dataset] = _positive(layout.get("upload_limit_bytes"), f"upload_limit_bytes of {dataset}")
    if len(set(upload_limits.values())) != 1:
        raise ValueError(f"The batch layouts disagree on the bytes per upload file: {upload_limits}")
    return {"answer_token_cap": cap, "max_requests_per_file": per_file,
            "max_bytes_per_file": upload_limits[MAIN_DATASETS[0]]}


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("A JSON object in the response contains duplicate fields")
    return result


def check_answer(request: dict, result: dict, repair_before_retry: bool) -> tuple[bool, object]:
    """The study's judgement of one provider answer: ``(True, {"response", "repair"})`` or ``(False, reason)``."""
    if result.get("status") != "generated":
        return False, f"provider answer status {result.get('status')!r} ({result.get('provider_response_status')})"
    schema = request["schema"]
    contract = study_contract.Request(request["id"], tuple(schema["required"]), request["messages"], schema)
    text = result.get("text")
    try:
        response = json.loads(text, object_pairs_hook=_unique_fields)
        study_contract.decode_response(contract, response)
        # Kept as parsed, like the answer archive the scoring reads; scoring decodes it again.
        return True, {"response": response, "repair": None}
    except (ValueError, TypeError, RecursionError) as exc:
        reason = str(exc) or type(exc).__name__
    if repair_before_retry:
        recovered = response_repair.repair_response(contract, text)
        if recovered is not None:
            response, operations = recovered
            return True, {"response": response, "repair": {"reason": reason, "operations": operations}}
    return False, reason


def dry_run(requests: list[dict], settings: dict, answer_token_cap: int) -> dict:
    """What a send would do, computed here: nothing is sent, reserved or written."""
    lines = BatchLines(settings["model"], settings["reasoning_effort"], answer_token_cap)
    sizes = [len(lines.line(request)) for request in requests]
    first_round = sum(lines.reservation_nanodollars(request) for request in requests)
    return {"endpoint": BATCH_ENDPOINT, "model": settings["model"], "reasoning_effort": settings["reasoning_effort"],
            "answer_token_cap": answer_token_cap, "requests": len(requests), "upload_bytes": sum(sizes),
            "largest_request_bytes": max(sizes),
            "most_cost_usd_first_round": first_round / NANODOLLARS_PER_DOLLAR,
            # Every answer unusable every time: the first round plus all answer retries.
            "most_cost_usd_with_all_retries": first_round * (1 + settings["max_retries"]) / NANODOLLARS_PER_DOLLAR,
            "max_retries": settings["max_retries"], "not_run_max_resends": settings["not_run_max_resends"],
            "delete_files_at_provider": settings["delete_files_at_provider"]}


def upload_file_numbers(sizes: list[int], max_requests: int, max_bytes: int) -> list[int]:
    """The upload file each request line goes into, as the shared code fills its files (MeteredBatch._add_planned):
    in request order, a new file when the next line would pass the requests or bytes per file or the queue limit."""
    from study_common.llm_batch.batch import BYTES_PER_QUEUED_TOKEN, QUEUE_TOKEN_LIMIT

    numbers, file, count, size, tokens = [], -1, 0, 0, 0
    for length in sizes:
        line_tokens = length // BYTES_PER_QUEUED_TOKEN + 1
        if length > max_bytes or line_tokens > QUEUE_TOKEN_LIMIT:
            raise ValueError(f"One request ({length} bytes) exceeds the {max_bytes} bytes per upload file")
        if (file < 0 or count + 1 > max_requests or size + length > max_bytes
                or tokens + line_tokens > QUEUE_TOKEN_LIMIT):
            file, count, size, tokens = file + 1, 0, 0, 0
        count, size, tokens = count + 1, size + length, tokens + line_tokens
        numbers.append(file)
    return numbers


def main_dry_run(by_dataset: dict[str, list[dict]], settings: dict, sizing: dict) -> dict:
    """What the main run would send in its first round, per dataset and in total; nothing is sent or written.
    A dataset's ``upload_files_with_its_requests`` counts the files holding at least one of its requests: the file
    at a dataset boundary counts for both datasets, ``total.upload_files`` once."""
    lines = BatchLines(settings["model"], settings["reasoning_effort"], sizing["answer_token_cap"])
    sizes, costs, owners = [], [], []
    for dataset in MAIN_DATASETS:
        for request in by_dataset[dataset]:
            sizes.append(len(lines.line(request)))
            costs.append(lines.reservation_nanodollars(request))
            owners.append(dataset)
    files = upload_file_numbers(sizes, sizing["max_requests_per_file"], sizing["max_bytes_per_file"])

    def part(indices):
        first_round = sum(costs[i] for i in indices)
        return {"requests": len(indices), "upload_bytes": sum(sizes[i] for i in indices),
                "largest_request_bytes": max(sizes[i] for i in indices),
                "most_cost_usd_first_round": first_round / NANODOLLARS_PER_DOLLAR,
                # Every answer unusable every time: the first round plus all answer retries.
                "most_cost_usd_with_all_retries":
                    first_round * (1 + settings["max_retries"]) / NANODOLLARS_PER_DOLLAR}

    datasets = {}
    for dataset in MAIN_DATASETS:
        indices = [i for i, owner in enumerate(owners) if owner == dataset]
        datasets[dataset] = {**part(indices), "upload_files_with_its_requests": len({files[i] for i in indices})}
    total = {**part(range(len(sizes))), "upload_files": files[-1] + 1}
    return {"run": MAIN_RUN, "endpoint": BATCH_ENDPOINT, "model": settings["model"],
            "reasoning_effort": settings["reasoning_effort"], "answer_token_cap": sizing["answer_token_cap"],
            "requests_per_upload_file": sizing["max_requests_per_file"],
            "bytes_per_upload_file": sizing["max_bytes_per_file"],
            "max_retries": settings["max_retries"], "not_run_max_resends": settings["not_run_max_resends"],
            "delete_files_at_provider": settings["delete_files_at_provider"], "datasets": datasets,
            "total": total}


def _returned_model(line: str | None) -> str | None:
    """The model the provider says answered, from its kept result line; the shared result does not carry it."""
    if line is None:
        return None
    body = (json.loads(line).get("response") or {}).get("body") or {}
    return body.get("model")


def _attempt_record(attempt: dict) -> dict:
    result = attempt["result"] or {}
    lines = [provider.get("line") for provider in attempt["provider_attempts"]]
    value = attempt["value"] or {}
    return {"round": attempt["round"], "label": attempt["label"], "provider_failure": attempt["provider_failure"],
            "provider_resends": max(0, len(attempt["provider_attempts"]) - 1),
            "status": result.get("status"), "finish_reason": result.get("provider_response_status"),
            "returned_model": _returned_model(lines[-1]) if lines and attempt["result"] is not None else None,
            "usage": result.get("usage"), "text": result.get("text"),
            "result_line_bytes": len(lines[-1].encode("utf-8")) if lines and lines[-1] is not None else None,
            "failure": attempt["failure"], "repair": value.get("repair"), "via": "batch"}


def _send_rounds(requests: list[dict], settings: dict, answer_token_cap: int, *, stage: str, ledger_path: Path,
                 limit_usd: str, wait_seconds: int | None, metered, batch_options: dict) -> dict:
    """All requests through the shared retry helper, in one cost record; the helper's answers in request order."""
    from study_common.llm.ledger import BudgetLedger
    from study_common.llm_batch.answer_retries import run_with_answer_retries

    if metered is None:
        metered = study_client(BudgetLedger(ledger_path, limit_usd), settings["model"],
                               settings["reasoning_effort"], answer_token_cap,
                               credential_file=workspace_credential_file())
    by_digest = {messages_digest(request["messages"]): request for request in requests}
    items = [batch_item(request) for request in requests]
    return run_with_answer_retries(
        metered, items, stage=stage, attempt_label=stage, max_retries=settings["max_retries"],
        check=lambda item, result: check_answer(by_digest[messages_digest(item["messages"])], result,
                                                settings["repair_before_retry"]),
        validate_messages=KnownMessages(requests), max_output_tokens=answer_token_cap,
        retries=settings["not_run_max_resends"], keep_outputs=True,
        delete_provider_files=settings["delete_files_at_provider"], wait_seconds=wait_seconds, **batch_options)


def _records(requests: list[dict], answers: list[dict], settings: dict, answer_token_cap: int,
             dataset: str | None = None) -> list[dict]:
    """One record per request, in request order; the main run adds the dataset."""
    records = []
    for request, answer in zip(requests, answers, strict=True):
        value = answer["value"] or {}
        records.append({"id": request["id"], **({} if dataset is None else {"dataset": dataset}),
                        "data_origin": request["data_origin"], "condition_id": request.get("condition_id"),
                        "endpoint": BATCH_ENDPOINT, "model": settings["model"],
                        "reasoning_effort": settings["reasoning_effort"], "answer_token_cap": answer_token_cap,
                        "status": answer["status"], "response": value.get("response"), "repair": value.get("repair"),
                        "attempts": [_attempt_record(attempt) for attempt in answer["attempts"]]})
    return records


def _write_records(output: Path, records: list[dict]) -> dict:
    """Write the records; returns the counts by status."""
    counts = {"usable": 0, "unusable": 0, "provider_failure": 0}
    with artifact(output) as stream:
        for record in records:
            counts[record["status"]] += 1
            write_record(stream, record)
    return counts


def send(requests: list[dict], settings: dict, answer_token_cap: int, *, stage: str, ledger_path: Path,
         limit_usd: str, output: Path, wait_seconds: int | None = None, metered=None,
         batch_options: dict | None = None) -> dict:
    """Send through the shared retry helper and write one record per request, in request order.
    ``metered`` and ``batch_options`` (e.g. polling) are for offline tests against a fake provider."""
    outcome = _send_rounds(requests, settings, answer_token_cap, stage=stage, ledger_path=ledger_path,
                           limit_usd=limit_usd, wait_seconds=wait_seconds, metered=metered,
                           batch_options=batch_options or {})
    counts = _write_records(output, _records(requests, outcome["answers"], settings, answer_token_cap))
    return {"answers": counts, "rounds": len(outcome["reports"])}


def main_results_file(results_folder: Path, dataset: str) -> Path:
    return results_folder / f"{dataset}-results.jsonl"


def send_main(by_dataset: dict[str, list[dict]], settings: dict, sizing: dict, *, ledger_path: Path,
              limit_usd: str, results_folder: Path, wait_seconds: int | None = None, metered=None,
              batch_options: dict | None = None) -> dict:
    """Send all four datasets together, in one cost record, with the sizes of :func:`main_sizing`; write one results
    file per dataset in the order of its prompt file, with the answers the direct run (:func:`send_direct`) got for
    requests the provider did not run, read from its cost record (nothing is sent without batch here). ``metered``
    and ``batch_options`` are for offline tests."""
    cap = sizing["answer_token_cap"]
    requests = [request for dataset in MAIN_DATASETS for request in by_dataset[dataset]]
    limits = {"max_requests_per_file": sizing["max_requests_per_file"],
              "max_bytes_per_file": sizing["max_bytes_per_file"]}
    # The sizes come last: test options cannot replace them.
    outcome = _send_rounds(requests, settings, cap, stage=MAIN_RUN, ledger_path=ledger_path, limit_usd=limit_usd,
                           wait_seconds=wait_seconds, metered=metered,
                           batch_options={**(batch_options or {}), **limits})
    records, start = {}, 0
    for dataset in MAIN_DATASETS:
        count = len(by_dataset[dataset])
        records[dataset] = _records(by_dataset[dataset], outcome["answers"][start:start + count], settings, cap,
                                    dataset)
        start += count
    direct_ledger = _existing_ledger(results_folder / DIRECT_LEDGER_NAME)
    if direct_ledger is not None:
        replay = study_client(direct_ledger, settings["model"], settings["reasoning_effort"], cap)
        records = _direct_round(by_dataset, records, settings, cap, replay, send=False)["records"]
    datasets = {}
    for dataset in MAIN_DATASETS:
        output = main_results_file(results_folder, dataset)
        datasets[dataset] = {"answers": _write_records(output, records[dataset]),
                             "sent_without_batch": sum(map(_sent_without_batch, records[dataset])),
                             "results_file": str(output)}
    used = outcome["reports"][0]["limits"]  # as the shared code reports them
    return {"datasets": datasets, "rounds": len(outcome["reports"]),
            "requests_per_upload_file": used["requests_per_file"], "bytes_per_upload_file": used["bytes_per_file"],
            "not_run": not_run_list(by_dataset, records, settings, cap)}


def not_run_list(by_dataset: dict[str, list[dict]], records: dict[str, list[dict]], settings: dict,
                 answer_token_cap: int, *, listed=None) -> dict:
    """The requests the provider did not run, per dataset, from their records (the results files' format), with
    what sending them one at a time without the Batch API would cost at the normal (Standard) price. Nothing is
    sent here. ``listed`` chooses the records listed (default: status ``provider_failure``); each listed request
    says whether it was already sent without batch (``sent_without_batch``).

    - Most: the synchronous client's own upper bound on one attempt at the normal price (its reservation), summed
      over the requests; and the same with every answer retry used.
    - Likely: the measured average of this run's answered requests (status usable or unusable) of the same dataset,
      each priced at the normal price from the usage its record keeps, all its answer attempts counted; the run's
      average when the dataset has no answered request; None when the run has none."""
    from study_common.llm.pricing import MODELS, generation_cost, generation_reservation

    price = MODELS[settings["model"]]  # Standard: the Batch API costs half (study_common.llm.pricing.batch_price)
    client = study_client(None, settings["model"], settings["reasoning_effort"], answer_token_cap)
    listed = listed or (lambda record: record["status"] == "provider_failure")

    def most(request):
        _, _, input_bound = client.build_messages_request(
            request["messages"], validate_messages=lambda messages: None, max_output_tokens=answer_token_cap,
            response_format=batch_item(request)["response_format"])
        return generation_reservation(price, input_bound, answer_token_cap)

    def measured(record):
        usages = [attempt["usage"] for attempt in record["attempts"] if attempt.get("usage") is not None]
        return sum(generation_cost(price, usage["input_tokens"], usage.get("cached_input_tokens", 0),
                                   usage["output_tokens"]) for usage in usages)

    answered = {dataset: [measured(record) for record in records[dataset] if record["status"] != "provider_failure"]
                for dataset in MAIN_DATASETS}
    everywhere = [cost for costs in answered.values() for cost in costs]
    retries = 1 + settings["max_retries"]
    datasets, total = {}, {"count": 0, "most_cost_usd_one_attempt_each": 0.0, "most_cost_usd_with_all_retries": 0.0,
                           "likely_cost_usd": 0.0}
    for dataset in MAIN_DATASETS:
        missing = [(request, record) for request, record in zip(by_dataset[dataset], records[dataset], strict=True)
                   if listed(record)]
        bound = sum(most(request) for request, _ in missing)
        basis, scope = (answered[dataset], "dataset") if answered[dataset] else (everywhere, "run")
        average = sum(basis) / len(basis) if basis else None
        likely = (0.0 if not missing else None if average is None
                  else average * len(missing) / NANODOLLARS_PER_DOLLAR)
        datasets[dataset] = {
            "count": len(missing),
            "requests": [{"id": request["id"], "reason": record["attempts"][-1]["provider_failure"],
                          "sent_without_batch": _sent_without_batch(record)} for request, record in missing],
            "most_cost_usd_one_attempt_each": bound / NANODOLLARS_PER_DOLLAR,
            "most_cost_usd_with_all_retries": bound * retries / NANODOLLARS_PER_DOLLAR,
            "likely_cost_usd": likely,
            "likely_from": {"scope": scope, "answered_requests": len(basis),
                            "average_usd_per_request": None if average is None
                            else average / NANODOLLARS_PER_DOLLAR}}
        total["count"] += len(missing)
        total["most_cost_usd_one_attempt_each"] += datasets[dataset]["most_cost_usd_one_attempt_each"]
        total["most_cost_usd_with_all_retries"] += datasets[dataset]["most_cost_usd_with_all_retries"]
        if total["likely_cost_usd"] is not None:
            total["likely_cost_usd"] = None if likely is None else total["likely_cost_usd"] + likely
    return {"price": {"kind": "normal (Standard) price, without the Batch API",
                      "input_usd_per_million": price.input_rate / 1000,
                      "cached_input_usd_per_million": price.cached_input_rate / 1000,
                      "output_usd_per_million": price.output_rate / 1000,
                      "source": price.price_source, "checked": price.price_checked},
            "datasets": datasets, "total": total}


# --- the main run's requests the provider did not run, sent without the Batch API -------------------------------

def _batch_attempts(record: dict) -> list[dict]:
    return [attempt for attempt in record["attempts"] if attempt.get("via", "batch") == "batch"]


def _sent_without_batch(record: dict) -> bool:
    return any(attempt.get("via") == "direct" for attempt in record["attempts"])


def _batch_not_run(record: dict) -> bool:
    """Whether the provider did not run the request's last batch attempt (in its first round, or in an answer retry
    after unusable answers): only such requests are sent without batch."""
    batch = _batch_attempts(record)
    return bool(batch) and batch[-1]["provider_failure"] is not None


def _direct_allowed(record: dict, settings: dict) -> int:
    """The attempts the study's answer rule leaves a request from the batch round the provider did not run."""
    return 1 + settings["max_retries"] - _batch_attempts(record)[-1]["round"]


def _direct_open(record: dict, settings: dict) -> bool:
    """Whether a request the provider did not run in the batch run still has attempts to send without batch: none
    sent yet, or its last answer was unusable with answer retries left (a run stopped in between)."""
    if not _batch_not_run(record):
        return False
    direct = [attempt for attempt in record["attempts"] if attempt.get("via") == "direct"]
    return not direct or (direct[-1]["provider_failure"] is None and direct[-1]["failure"] is not None
                          and len(direct) < _direct_allowed(record, settings))


def _existing_ledger(path: Path):
    """The cost record at ``path``, opened with the spending limit it holds, for reading; None when there is none.
    The shared ledger opens only with its own limit, which cannot change once it is set."""
    import sqlite3
    from contextlib import closing
    from decimal import Decimal
    from study_common.llm.ledger import BudgetLedger

    if not path.exists():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        (limit,) = connection.execute("SELECT limit_nanodollars FROM provider_budget WHERE singleton=1").fetchone()
    return BudgetLedger(path, str(Decimal(limit) / NANODOLLARS_PER_DOLLAR))


def read_main_results(results_folder: Path, by_dataset: dict[str, list[dict]], settings: dict,
                      answer_token_cap: int) -> dict[str, list[dict]]:
    """The main run's results files, one per dataset, checked against the prompt files (the same requests in the
    same order) and against what is sent now (model, effort, answer cap, origin)."""
    expected = {"model": settings["model"], "reasoning_effort": settings["reasoning_effort"],
                "answer_token_cap": answer_token_cap}
    results = {}
    for dataset in MAIN_DATASETS:
        path = main_results_file(results_folder, dataset)
        try:
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        except FileNotFoundError:
            raise ValueError(f"No results file of {dataset} at {path}: the main run (main --send) writes it") from None
        if [row.get("id") for row in rows] != [request["id"] for request in by_dataset[dataset]]:
            raise ValueError(f"The results file of {dataset} ({path}) does not hold the requests of its prompt file "
                             "in their order")
        for row, request in zip(rows, by_dataset[dataset]):
            for field, value in {**expected, "dataset": dataset, "data_origin": request["data_origin"]}.items():
                if row.get(field) != value:
                    raise ValueError(f"The results file of {dataset} has {field} {row.get(field)!r} for "
                                     f"{row['id']}; the main run sends {value!r}")
        results[dataset] = rows
    return results


def _direct_attempt(round_number: int, label: str, row: dict, value=None, failure=None) -> dict:
    """One attempt sent without batch, from its row in the direct cost record: the batch attempt's fields plus
    ``via``. The synchronous client keeps neither the model the provider says answered nor a result line, so
    ``returned_model`` and ``result_line_bytes`` stay None."""
    answered = row["status"] == "succeeded"
    result = row["result"] if answered else {}
    reason = None
    if not answered:  # worded as the batch path words it ("batch request not_processed (batch_expired)")
        code = (row["failure"] or {}).get("code") or (row["failure"] or {}).get("error_class")
        reason = f"direct request {row['status']}" + (f" ({code})" if code else "")
    return {"round": round_number, "label": label, "provider_failure": reason, "provider_resends": 0,
            "status": result.get("status"), "finish_reason": result.get("provider_response_status"),
            "returned_model": None, "usage": result.get("usage"), "text": result.get("text"),
            "result_line_bytes": None, "failure": failure, "repair": (value or {}).get("repair"), "via": "direct"}


def _direct_outcome(metered, request: dict, record: dict, settings: dict, cap: int, validate, *, send: bool) -> dict:
    """One request the provider did not run in the batch run, under the study's answer rule without batch.

    The request gets the attempts the rule leaves it from the round the provider did not run: check, repair first,
    then the remaining answer retries, all without batch (the same request). Attempt k is labelled ``direct`` (k =
    0), else ``direct.answer-retry-k``, so the cost record keys each attempt apart. Every attempt is read from the
    direct cost record; with ``send``, one it does not hold yet is sent through the shared synchronous client
    (the identical request body as a batch line, at the normal price). An attempt recorded without an answer (the
    call failed at the provider) ends the request: the shared cost record never sends that exact attempt again.
    Returns ``{"status", "value", "attempts", "sent", "failed_now", "error"}``: ``failed_now``, a call of this run
    failed at the provider; ``error``, a stop before anything was recorded (no API key, the spending limit
    reached), after which nothing more is sent."""
    from study_common.llm.errors import ProviderError
    from study_common.llm.ledger import request_key
    from study_common.llm_batch.answer_retries import round_label

    first_round = _batch_attempts(record)[-1]["round"]
    response_format = batch_item(request)["response_format"]
    _, body, _ = metered.build_messages_request(request["messages"], validate_messages=validate,
                                                max_output_tokens=cap, response_format=response_format)
    outcome = {"status": None, "value": None, "attempts": [], "sent": 0, "failed_now": False, "error": None}
    for number in range(_direct_allowed(record, settings)):
        label = round_label(DIRECT_LABEL, number)
        # The key the shared client gives this attempt in its cost record (MeteredClient._cache_request).
        key = request_key(metered._cache_request(body, label))
        row = metered.ledger.lookup(MAIN_RUN, [key]).get(key)
        if row is None:
            if not send:
                break
            try:
                metered.call_messages_sync(request["messages"], validate_messages=validate, stage=MAIN_RUN,
                                           max_output_tokens=cap, attempt_label=label,
                                           response_format=response_format)
            except ProviderError as error:
                if metered.ledger.lookup(MAIN_RUN, [key]).get(key) is None:
                    outcome["error"] = error  # nothing recorded, so nothing reached the provider
                    break
                outcome["failed_now"] = True
            outcome["sent"] += 1
            row = metered.ledger.lookup(MAIN_RUN, [key])[key]  # what a later run reads, byte for byte
        if row["status"] != "succeeded":
            outcome["attempts"].append(_direct_attempt(first_round + number, label, row))
            outcome.update(status="provider_failure", value=None)
            break
        usable, detail = check_answer(request, row["result"], settings["repair_before_retry"])
        value, failure = (detail, None) if usable else (None, detail)
        outcome["attempts"].append(_direct_attempt(first_round + number, label, row, value, failure))
        outcome.update(status="usable" if usable else "unusable", value=value)
        if usable:
            break
    return outcome


def _direct_round(by_dataset: dict[str, list[dict]], records: dict[str, list[dict]], settings: dict, cap: int,
                  metered, *, send: bool) -> dict:
    """The records with the attempts without batch of every request the provider did not run in the batch run:
    its batch attempts first, then the direct ones; status, response and repair from the last of them. With
    ``send``, attempts not yet in the direct cost record are sent until one fails at the provider; then nothing
    more is sent (such a failure, e.g. the account or a provider outage, may hit the next requests too), and
    ``stopped`` says why. Returns ``{"records", "sent", "stopped"}``."""
    validate = KnownMessages([request for dataset in MAIN_DATASETS for request in by_dataset[dataset]])
    merged, sent, stopped = {}, 0, None
    for dataset in MAIN_DATASETS:
        merged[dataset] = []
        for request, record in zip(by_dataset[dataset], records[dataset], strict=True):
            if not _batch_not_run(record):
                merged[dataset].append(record)
                continue
            outcome = _direct_outcome(metered, request, record, settings, cap, validate, send=send and stopped is None)
            sent += outcome["sent"]
            if outcome["error"] is not None:
                stopped = (" ".join(str(outcome["error"]).split())
                           + ". Nothing more was sent; the results files hold the answers so far")
            elif outcome["failed_now"] and stopped is None:
                stopped = (f"The direct call of {request['id']} failed at the provider "
                           f"({outcome['attempts'][-1]['provider_failure']}); it is recorded as a failed attempt, "
                           "and its cost record does not send it again. Nothing more was sent; the results files "
                           "hold the answers so far, and running the command again sends the requests not tried yet")
            value = outcome["value"] or {}
            merged[dataset].append({**record, "status": outcome["status"] or "provider_failure",
                                    "response": value.get("response"), "repair": value.get("repair"),
                                    "attempts": _batch_attempts(record) + outcome["attempts"]})
    return {"records": merged, "sent": sent, "stopped": stopped}


def direct_plan(by_dataset: dict[str, list[dict]], settings: dict, sizing: dict, results_folder: Path) -> dict:
    """The dry run of ``main --direct``; nothing is sent or written. From the main run's results files, and from
    the direct cost record when there is one (read only): the requests the provider did not run in the batch run
    and still to send without batch, per dataset, with the estimate of :func:`not_run_list` (the likely cost from
    the usage the results files keep); and the requests already sent without batch."""
    cap = sizing["answer_token_cap"]
    records = read_main_results(results_folder, by_dataset, settings, cap)
    path = results_folder / DIRECT_LEDGER_NAME
    ledger = _existing_ledger(path)
    if ledger is not None:  # answers a stopped run got but did not write yet
        replay = study_client(ledger, settings["model"], settings["reasoning_effort"], cap)
        records = _direct_round(by_dataset, records, settings, cap, replay, send=False)["records"]
    done = {dataset: [{"id": record["id"], "status": record["status"],
                       "reason": record["attempts"][-1]["provider_failure"],
                       "answer_retries_left_to_send": _direct_open(record, settings)}
                      for record in records[dataset] if _sent_without_batch(record)] for dataset in MAIN_DATASETS}
    return {"run": MAIN_RUN, "direct": DIRECT, "endpoint": BATCH_ENDPOINT, "model": settings["model"],
            "reasoning_effort": settings["reasoning_effort"], "answer_token_cap": cap,
            "max_retries": settings["max_retries"], "repair_before_retry": settings["repair_before_retry"],
            "cost_record": str(path), "cost_record_exists": ledger is not None,
            "to_send": not_run_list(by_dataset, records, settings, cap,
                                    listed=lambda record: _direct_open(record, settings)),
            "already_sent_without_batch": done}


def send_direct(by_dataset: dict[str, list[dict]], settings: dict, sizing: dict, *, results_folder: Path,
                limit_usd: str, metered=None) -> dict:
    """``main --direct --send``: the requests of :func:`direct_plan`, one at a time without the Batch API, with the
    main run's model, effort, answer cap, message check and answer format, in their own cost record
    (``main/direct-ledger.sqlite``) with its own spending limit; then the results files are written again, every
    attempt kept. Running it again sends nothing twice. ``metered`` is for offline tests."""
    from study_common.llm.ledger import BudgetLedger

    cap = sizing["answer_token_cap"]
    records = read_main_results(results_folder, by_dataset, settings, cap)
    path = results_folder / DIRECT_LEDGER_NAME
    targets = sum(_batch_not_run(record) for dataset in MAIN_DATASETS for record in records[dataset])
    outcome = {"records": records, "sent": 0, "stopped": None}
    if targets:  # no cost record is made for nothing
        if metered is None:
            metered = study_client(BudgetLedger(path, limit_usd), settings["model"], settings["reasoning_effort"], cap,
                                   credential_file=workspace_credential_file(), timeout_seconds=DIRECT_TIMEOUT_SECONDS)
        outcome = _direct_round(by_dataset, records, settings, cap, metered, send=True)
    datasets = {}
    for dataset in MAIN_DATASETS:
        output = main_results_file(results_folder, dataset)
        _write_records(output, outcome["records"][dataset])
        # still_to_send: not sent yet, or answer retries not sent yet (the run stopped before them)
        counts = {"usable": 0, "unusable": 0, "provider_failure": 0, "still_to_send": 0}
        for record in outcome["records"][dataset]:
            if _batch_not_run(record):
                counts["still_to_send" if _direct_open(record, settings) else record["status"]] += 1
        datasets[dataset] = {"not_run_in_batch": sum(counts.values()), "without_batch": counts,
                             "results_file": str(output)}
    return {"direct": DIRECT, "cost_record": str(path), "calls_sent_now": outcome["sent"], "datasets": datasets,
            "spend": metered.ledger.snapshot() if targets else None, "stopped": outcome["stopped"]}


def _pending(pending) -> None:
    print(f"Batches are still running at the provider: {pending}. Run the same command again to collect them.")
    raise SystemExit(3)


def _direct_command(args) -> str:
    """The command line of ``main --direct`` with the folder of this one."""
    options = f" --folder {shlex.quote(str(args.folder))}" if args.folder is not None else ""
    return f"python -m quali_coding.preregistration.send_batches main --direct{options}"


def _direct_run(parser, args, by_dataset: dict, settings: dict, sizing: dict, folder: Path, extra: dict) -> None:
    results_folder = folder / MAIN_RUN
    plan = {**direct_plan(by_dataset, settings, sizing, results_folder), **extra}
    print(json.dumps(plan, indent=2))
    if not args.send:
        print(f"Dry run: nothing was sent. {plan['to_send']['total']['count']} requests to send {DIRECT}, in their own "
              f"cost record ({plan['cost_record']}). To send them: {_direct_command(args)} --send --limit-usd "
              "<amount> (that cost record's own spending limit, fixed once the record exists).")
        return
    if not args.limit_usd:
        parser.error("--send needs --limit-usd")
    summary = send_direct(by_dataset, settings, sizing, results_folder=results_folder, limit_usd=args.limit_usd)
    print(json.dumps(summary, indent=2))
    if summary["stopped"]:
        raise ValueError(summary["stopped"])


def _main_run(parser, args) -> None:
    gate, origin = release_gate(), data_origin()  # real data while the gate is off: refused here
    folder = args.folder or PREREGISTRATION_DIR / origin
    settings = study_settings()
    by_dataset = read_main_requests(folder, origin, gate)
    # Every main run on real data passes here (dry run, --send, --direct); invented requests are not registered.
    if origin == "real":
        check_registered_prompts(by_dataset, PROMPT_FREEZE_FILE)
    sizing = main_sizing(folder, by_dataset, settings)
    extra = {"data_origin": origin, "release_gate": gate, "api_key_from": key_source(workspace_credential_file())}
    if args.direct:
        _direct_run(parser, args, by_dataset, settings, sizing, folder, extra)
        return
    plan = {**main_dry_run(by_dataset, settings, sizing), **extra}
    print(json.dumps(plan, indent=2))
    if not args.send:
        print("Dry run: nothing was sent. Add --send and --limit-usd to send.")
        return
    if not args.limit_usd:
        parser.error("--send needs --limit-usd")
    results_folder = folder / MAIN_RUN
    summary = send_main(by_dataset, settings, sizing, ledger_path=args.ledger or results_folder / "ledger.sqlite",
                        limit_usd=args.limit_usd, results_folder=results_folder, wait_seconds=args.wait_seconds)
    print(json.dumps(summary, indent=2))
    count = summary["not_run"]["total"]["count"]
    if count:
        unsent = sum(not request["sent_without_batch"] for part in summary["not_run"]["datasets"].values()
                     for request in part["requests"])
        text = (f"{count} requests are recorded as not run (status provider_failure): the provider did not run them "
                f"in the batch run ({1 + settings['not_run_max_resends']} batch attempts each)")
        if count - unsent:
            text += (f", and for {count - unsent} of them a call without batch failed too (its cost record does not "
                     "send it again)")
        text += (". The costs above are estimates for sending them one at a time without the Batch API, at the "
                 "normal price; nothing was sent that way here.")
        if unsent:
            text += (f" To continue: first the dry run {_direct_command(args)} (the list and the estimate), then "
                     f"{_direct_command(args)} --send --limit-usd <amount> (their own cost record, "
                     f"main/{DIRECT_LEDGER_NAME}, with its own spending limit).")
        print(text)


def main(argv=None) -> None:
    """The command. Expected stops print one line on stderr and exit with status 1, without a traceback: the
    study's refusals (ValueError, among them the shared code's ContractError) and the shared code's sanitized
    provider stops (ProviderError, e.g. a spending limit reached). Batches still running exit with status 3."""
    from study_common.llm.errors import ProviderError
    from study_common.llm_batch.batch import BatchesPending

    try:
        _command(argv)
    except BatchesPending as pending:
        _pending(pending)
    except (ValueError, ProviderError) as stop:
        print("Stopped: " + " ".join(str(stop).split()), file=sys.stderr)
        raise SystemExit(1) from None


def _command(argv) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", choices=(MAIN_RUN, *sorted(RUN_FILES)),
                        help="main: the main run, all four datasets of Data-Origin; pilot: the pilot; "
                             "test: the paid test, the first pilot requests (needs --first)")
    parser.add_argument("--requests", type=Path, help="pilot and test: the pilot file from the pipeline "
                                                      f"(default: {PILOT_REQUESTS})")
    parser.add_argument("--first", type=int, help="Send only this many requests, from the start of the pilot order")
    parser.add_argument("--output", type=Path, help="pilot and test: results file (default: the run's own)")
    parser.add_argument("--folder", type=Path,
                        help="main: the folder with <dataset>/requests.jsonl.gz and <dataset>/batch-layout.json; "
                             "results and cost record go to its main/ (default: data/preregistration/<Data-Origin>)")
    parser.add_argument("--ledger", type=Path, help="The cost record of this run (default: the run's own)")
    parser.add_argument("--send", action="store_true", help="Really send; without it, nothing leaves this computer")
    parser.add_argument("--limit-usd", help="Spending limit of the cost record; required with --send, "
                                            "fixed once the record exists")
    parser.add_argument("--wait-seconds", type=int, help="Stop waiting after this long; run again to collect")
    parser.add_argument("--direct", action="store_true",
                        help=f"main: the requests the provider did not run in the batch run, {DIRECT}, in their own "
                             f"cost record (main/{DIRECT_LEDGER_NAME}); without --send, their list and cost estimate")
    args = parser.parse_args(argv)
    if args.run == MAIN_RUN:
        if args.requests is not None or args.first is not None or args.output is not None:
            parser.error("--requests, --first and --output are for the pilot and the paid test; "
                         "the main run reads all four prompt files")
        if args.direct and (args.ledger is not None or args.wait_seconds is not None):
            parser.error(f"--direct has its own cost record (main/{DIRECT_LEDGER_NAME}) and waits for no batch: "
                         "--ledger and --wait-seconds are for the batch run")
        _main_run(parser, args)
        return
    if args.folder is not None or args.direct:
        parser.error("--folder and --direct are for the main run")
    if args.first is not None and args.first < 1:
        parser.error("--first must be at least 1")
    if args.run == "test" and args.first is None:
        parser.error("The paid test needs --first")
    if args.run == "pilot" and args.first is not None:
        parser.error("The pilot sends all its requests; use the test run for a part")
    output, ledger = RUN_FILES[args.run]
    output, ledger = args.output or output, args.ledger or ledger

    settings = study_settings()
    cap = settings["pilot_answer_token_cap"]
    # Every request is checked; only the first ones go out in a paid test.
    requests = read_requests(args.requests or PILOT_REQUESTS)[:args.first]
    plan = {**dry_run(requests, settings, cap), "api_key_from": key_source(workspace_credential_file())}
    print(json.dumps(plan, indent=2))
    if not args.send:
        print("Dry run: nothing was sent. Add --send and --limit-usd to send.")
        return
    if not args.limit_usd:
        parser.error("--send needs --limit-usd")
    summary = send(requests, settings, cap, stage=args.run, ledger_path=ledger, limit_usd=args.limit_usd,
                   output=output, wait_seconds=args.wait_seconds)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
