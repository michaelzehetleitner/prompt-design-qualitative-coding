"""The sending command's answers (send_batches.py, one results file per dataset) as the answer records the scoring
reads: one record per request, in the order of the results file, which is the order of the prompt
file.

Attempts are numbered from 1 (the sending command counts its rounds from 0). An attempt the provider did not run is
no answer attempt; attempts sent without the Batch API continue the numbering of the batch attempts. A usable answer
is valid, its earlier attempts are its failed attempts, and a repair names the accepted attempt. An answer unusable
on every attempt is a response failure. A request the provider never ran (status provider_failure) is recorded as
not run: scoring leaves it out and reports it. The scoring step checks the records (order, origin, retry and repair
rules); nothing is checked twice here.
"""
import argparse
import json
from pathlib import Path

from study_common.coder_stage_io import artifact, write_record

from .response_repair import repair_before_retry as configured_repair
from .study_contract import PROVIDER_NOT_RUN, RESPONSE_FAILURE, response_max_retries

STATUS = {"usable": "valid", "unusable": RESPONSE_FAILURE, "provider_failure": PROVIDER_NOT_RUN}


def answer_record(result: dict, max_retries: int, repair_before_retry: bool) -> dict:
    """One results record of the sending command as the answer record the scoring reads."""
    status = STATUS[result["status"]]
    answered = [attempt for attempt in result["attempts"] if attempt["status"] is not None]
    failed = [{"attempt": attempt["round"] + 1, "reason": attempt["failure"], "raw_response": attempt["text"]}
              for attempt in answered if attempt["failure"] is not None]
    attempts = answered[-1]["round"] + 1 if status != PROVIDER_NOT_RUN else len(answered)
    repair = result["repair"]
    if repair is not None:
        repair = {"attempt": attempts, "reason": repair["reason"], "operations": repair["operations"],
                  "raw_response": answered[-1]["text"]}
    return {"id": result["id"], "data_origin": result["data_origin"], "max_retries": max_retries,
            "repair_before_retry": repair_before_retry, "response_status": status, "attempts": attempts,
            "failed_attempts": failed, "repair": repair, "response": result["response"]}


def convert(results: Path, output: Path, *, max_retries: int | None = None,
            repair_before_retry: bool | None = None) -> dict:
    """Write the answer records; returns the number of requests by answer status."""
    max_retries = response_max_retries(max_retries)
    repair_before_retry = configured_repair(repair_before_retry)
    counts = dict.fromkeys(STATUS.values(), 0)
    with artifact(output) as stream, results.open(encoding="utf-8") as lines:
        for line in lines:
            result = json.loads(line)
            record = answer_record(result, max_retries, repair_before_retry)
            counts[record["response_status"]] += 1
            write_record(stream, record)
    return counts


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", type=Path, help="The dataset's results file of the sending command")
    p.add_argument("output", type=Path)
    p.add_argument("--max-retries", type=int)
    p.add_argument("--repair-before-retry", action=argparse.BooleanOptionalAction, default=None)
    args = p.parse_args()
    convert(args.results, args.output, max_retries=args.max_retries, repair_before_retry=args.repair_before_retry)
