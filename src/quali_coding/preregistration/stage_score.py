"""Join answers to human references after answering."""
import argparse
import csv
from dataclasses import asdict
from itertools import groupby, zip_longest
import json
from pathlib import Path

from .study_contract import (ANSWER_FIELD, FAILED_JUDGMENT, NOT_RUN_JUDGMENT, PROVIDER_NOT_RUN, RESPONSE_FAILURE,
                             Request, answer_ids, conditions, decode_response, response_max_retries)
from .response_repair import repair_before_retry as configured_repair, repair_response
from .quote_check import quote_status, unmatched_word_similarity
from study_common.coder_stage_io import artifact, records


FIELDS = ("data_origin", "dataset", "cluster_id", "target_id", "role", "question_id", "condition_id",
          "examples", "reasoning", "quote", "bundle", "rater", "reference", "verdict", "n_options",
          "is_derived", "quote_status", "quote_word_similarity", "reasoning_words", "yes_without_passage", "no_with_verbatim_passage",
          "repaired_request_id", "repaired_attempt", "repair_operations", "corrected_fields")


def _repair_fields(request_id: str, attempt: int, operations: list[str]) -> dict:
    return {"repaired_request_id": request_id, "repaired_attempt": attempt,
            "repair_operations": json.dumps(operations, ensure_ascii=False)}


def _answer_to_score(request: Request, archive: dict, max_retries: int, repair_before_retry: bool):
    """Use the provider's recorded outcome. Replay prior formatting failures only for older archives."""
    if "max_retries" in archive and (type(archive["max_retries"]) is not int or archive["max_retries"] != max_retries):
        raise ValueError("Response archive has a different retry policy")
    if "repair_before_retry" in archive and archive["repair_before_retry"] is not repair_before_retry:
        raise ValueError("Response archive has a different repair policy")
    max_attempts = 1 + max_retries
    status = archive.get("response_status", "valid")
    attempts = archive.get("attempts", 1)
    response = archive["response"]
    fewest = 0 if status == PROVIDER_NOT_RUN else 1
    if type(attempts) is not int or not fewest <= attempts <= max_attempts:
        raise ValueError("Invalid number of attempts in the response archive")
    if status == RESPONSE_FAILURE:
        if response is not None or attempts != max_attempts:
            raise ValueError(f"A terminal response failure requires {max_attempts} unsuccessful attempts")
        failed = attempts
    elif status == PROVIDER_NOT_RUN:
        # The provider never ran the next attempt; every attempt it did run was unusable.
        if response is not None or attempts == max_attempts:
            raise ValueError("A request the provider did not run has no response and an attempt left")
        failed = attempts
    elif status == "valid" and response is not None:
        failed = attempts - 1
    else:
        raise ValueError("Invalid response archive status")
    history = archive.get("failed_attempts", [])
    if not isinstance(history, list) or [row["attempt"] for row in history] != list(range(1, failed + 1)):
        raise ValueError("Expected the archived failed attempts in order")

    if "repair" in archive:
        repair = archive["repair"]
        if repair is None:
            return response, {}
        if (not repair_before_retry or status != "valid" or not isinstance(repair, dict) or repair.get("attempt") != attempts
                or "raw_response" not in repair or not isinstance(repair.get("reason"), str)
                or not isinstance(repair.get("operations"), list)
                or not all(isinstance(op, str) for op in repair["operations"])):
            raise ValueError("A recorded repair must identify the final accepted attempt and its operations")
        return response, _repair_fields(request.id, attempts, repair["operations"])

    # Before correction ran at each attempt, a later valid (or failed) reply
    # could conceal a usable earlier reply. Replay in order without issuing calls.
    if not repair_before_retry:
        return response, {}
    for row in history:
        recovered = repair_response(request, row["raw_response"])
        if recovered is not None:
            corrected, operations = recovered
            return corrected, _repair_fields(request.id, row["attempt"], operations)
    return response, {}


def _matched(prompts, answers, origin):
    for request, answer in zip_longest(records(prompts), records(answers)):
        if request is None or answer is None or request["id"] != answer["id"]:
            raise ValueError("Each archived request must have its matching response in the same position")
        if request.get("data_origin") != origin or answer.get("data_origin") != origin:
            raise ValueError("Request, answer and reference must originate from the same study mode")
        yield request, answer


def _write_group(writer, target, condition, pairs, origin, max_retries, repair_before_retry):
    expected = target["references"].keys()
    raters = ({"A": target["references"], "B": target["references_b"]}
              if "references_b" in target else {"reference": target["references"]})
    # Quali-Trends interviews without a second rater are scored against rater A only.
    raters = {rater: refs for rater, refs in raters.items() if refs is not None}
    # Civic: each single coder is a further reference, only on the reports that coder coded.
    for rater, refs in target.get("references_single", {}).items():
        if rater in raters or refs.keys() != expected:
            raise ValueError(f"A further reference must have a new rater name and every question: {rater}")
        raters[rater] = refs
    common = {**asdict(condition), "data_origin": origin, "dataset": target["dataset"],
              "cluster_id": target["cluster_id"], "target_id": target["target_id"],
              "role": target.get("role", ""), "condition_id": condition.id}
    for key in ("examples", "reasoning", "quote"):
        common[key] = int(common[key])
    verdicts = {}
    for record, archive in pairs:
        request = Request(record["id"], tuple(record["question_ids"]), record["messages"], record["schema"])
        reply, repair = _answer_to_score(request, archive, max_retries, repair_before_retry)
        decoded = decode_response(request, reply) if reply is not None else {}
        # Left out of scoring and reported: every code of a request the provider never ran.
        missing = NOT_RUN_JUDGMENT if archive.get("response_status") == PROVIDER_NOT_RUN else FAILED_JUDGMENT
        # The answer is read under the model's answer name; everything scored is keyed by the internal id.
        for name, key in answer_ids(request).items():
            if key in verdicts or key not in expected:
                raise ValueError(f"Unexpected or repeated question in target/condition: {key}")
            opts = request.schema["properties"][name]["properties"][ANSWER_FIELD]["enum"]
            if reply is None:
                verdicts[key] = missing
                for rater, refs in raters.items():
                    writer.writerow({**common, "question_id": key, "verdict": missing,
                                     "rater": rater, "reference": refs[key], "n_options": len(opts)-1,
                                     "is_derived": 0})
                continue
            fields = decoded[name]
            value = fields[ANSWER_FIELD]
            verdicts[key] = value
            quote = fields.get("quote")
            status = quote_status(quote, target["text"])
            similarity = unmatched_word_similarity(quote, target["text"]) if status == "unmatched" else None
            outcome = {"question_id": key, "verdict": value, "n_options": len(opts)-1,
                       "is_derived": 0, "quote_status": status, "quote_word_similarity": similarity,
                       "reasoning_words": len(fields["reasoning"].split()) if "reasoning" in fields else "",
                       "yes_without_passage": int(value in ("Yes", "Ja") and status == "no passage"),
                       "no_with_verbatim_passage": int(value in ("No", "Nein") and status == "verbatim")}
            if repair:
                outcome.update(repair, corrected_fields=json.dumps(fields, ensure_ascii=False))
            for rater, refs in raters.items():
                writer.writerow({**common, **outcome, "rater": rater, "reference": refs[key]})
    if verdicts.keys() != expected:
        raise ValueError("Missing answers for one or more registered questions")


def score(selected: Path, prompts: Path, answers: Path, output: Path, *, max_retries: int | None = None,
          repair_before_retry: bool | None = None, grouping_levels: list[str] | None = None):
    max_retries = response_max_retries(max_retries)
    repair_before_retry = configured_repair(repair_before_retry)
    sample = json.loads(selected.read_text(encoding="utf-8"))
    targets = {t["target_id"]: t for t in sample["targets"]}
    design = {c.id: c for c in conditions(grouping_levels)}
    remaining = {(tid, cid) for tid in targets for cid in design}
    with artifact(output) as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        grouped = groupby(_matched(prompts, answers, sample["data_origin"]),
                          key=lambda x: (x[0]["target_id"], x[0]["condition_id"]))
        for (tid, cid), pairs in grouped:
            if (tid, cid) not in remaining:
                raise ValueError("Unexpected or repeated target/condition")
            remaining.remove((tid, cid))
            _write_group(writer, targets[tid], design[cid], pairs, sample["data_origin"], max_retries, repair_before_retry)
        if remaining:
            raise ValueError("Missing entire target/condition groups")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("selected", "prompts", "answers", "output"):
        p.add_argument(field, type=Path)
    p.add_argument("--max-retries", type=int, help="Expected formatting retries after the first attempt")
    p.add_argument("--repair-before-retry", action=argparse.BooleanOptionalAction, default=None,
                   help="Expected deterministic repair policy, also used for pre-policy archives")
    p.add_argument("--grouping-levels", nargs="+", help="Registered question-grouping levels, in order")
    args = p.parse_args()
    score(args.selected, args.prompts, args.answers, args.output, max_retries=args.max_retries,
          repair_before_retry=args.repair_before_retry, grouping_levels=args.grouping_levels)
