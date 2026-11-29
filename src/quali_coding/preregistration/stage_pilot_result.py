"""Set the main batch size and the main-run answer token cap from the results of a sent pilot.

The results file is the one send_batches.py writes: one record per pilot request, in pilot order, with every
attempt. The provider only sees the shared code's own request keys, so results are matched to requests by our ID.
"""
import argparse
import json
from pathlib import Path
import re

from study_common.coder_stage_io import artifact, write_record


def answer_tokens(attempt: dict) -> int:
    """Answer tokens of one provider answer; the only place that knows where the count is kept."""
    tokens = (attempt.get("usage") or {}).get("output_tokens")
    if type(tokens) is not int or tokens < 1:
        raise ValueError("Each pilot answer needs a positive number of answer tokens")
    return tokens


def _jsonl(path: Path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def pilot_measurement(requests: Path, results: Path, pilot_count: int,
                      pilot_answer_token_cap: int) -> tuple[int, int]:
    """``(result bytes of the first round, longest answer in tokens)`` over all pilot requests."""
    expected = []
    for row in _jsonl(requests):
        key = row.get("id")
        if not isinstance(key, str) or not key or key in expected:
            raise ValueError("Each pilot request needs a unique ID")
        expected.append(key)
    if len(expected) != pilot_count:
        raise ValueError("Unexpected number of requests in the pilot upload")

    size = longest = 0
    received = []
    for row in _jsonl(results):
        received.append(row.get("id"))
        attempts = row.get("attempts") or []
        first = attempts[0] if attempts else {}
        if first.get("round") != 0 or first.get("provider_failure") is not None or first.get("status") is None:
            raise ValueError("Each pilot request needs a provider answer in the first round")
        line_bytes = first.get("result_line_bytes")
        if type(line_bytes) is not int or line_bytes < 1:
            raise ValueError("Each first-round answer needs the size of the provider's result line")
        # The provider's result line as it was downloaded, envelope included: what a result file holds.
        size += line_bytes
        model = row.get("model")
        for attempt in attempts:
            if attempt.get("status") is None:
                continue  # a provider failure in a later round has no answer to measure
            if not isinstance(model, str) or not re.fullmatch(
                    re.escape(model) + r"(?:-\d{4}-\d{2}-\d{2})?", attempt.get("returned_model") or ""):
                raise ValueError("The returned model differs from the pilot request")
            tokens = answer_tokens(attempt)
            if tokens >= pilot_answer_token_cap or attempt.get("finish_reason") == "length":
                # The answer may have been cut off; the main-run cap must not rest on it.
                raise ValueError("A pilot answer reached the pilot answer token cap")
            longest = max(longest, tokens)
    if received != expected:
        raise ValueError("The pilot results must hold exactly one record per pilot request, in pilot order")
    return size, longest


def calibrate(requests: Path, results: Path | None, output: Path, pilot_count: int,
              max_requests: int, target_result_bytes: int, *, pilot_answer_token_cap: int,
              main_answer_token_cap_factor: int, await_final_wording: bool = False) -> dict:
    if min(pilot_count, max_requests, target_result_bytes, pilot_answer_token_cap,
           main_answer_token_cap_factor) < 1:
        raise ValueError("Pilot size, main request ceiling, result byte target, pilot answer token cap "
                         "and main answer token cap factor must be positive")
    if await_final_wording and results is not None:
        raise ValueError("The sizing pilot must use the final prompt wording")
    size, longest = (pilot_measurement(requests, results, pilot_count, pilot_answer_token_cap)
                     if results is not None else (None, None))
    # One request is the smallest possible batch. The output target is an estimate.
    limit = None if size is None else min(max_requests, max(1, target_result_bytes * pilot_count // size))
    status = "awaiting pilot download" if size is None else "calibrated"
    summary = {"status": "awaiting final prompt wording" if await_final_wording else status,
               "pilot_requests": pilot_count, "pilot_result_bytes": size, "request_ceiling": max_requests,
               "target_result_bytes": target_result_bytes, "main_requests_per_batch": limit,
               "pilot_answer_token_cap": pilot_answer_token_cap,
               "main_answer_token_cap_factor": main_answer_token_cap_factor,
               "pilot_longest_answer_tokens": longest,
               "main_answer_token_cap": None if longest is None else main_answer_token_cap_factor * longest}
    with artifact(output) as stream:
        write_record(stream, summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("pilot_count", type=int)
    parser.add_argument("max_requests", type=int)
    parser.add_argument("target_result_bytes", type=int)
    parser.add_argument("requests", type=Path)
    parser.add_argument("results", type=Path, nargs="?")
    parser.add_argument("--pilot-answer-token-cap", type=int, required=True)
    parser.add_argument("--main-answer-token-cap-factor", type=int, required=True)
    parser.add_argument("--await-final-wording", action="store_true")
    args = parser.parse_args()
    calibrate(args.requests, args.results, args.output, args.pilot_count, args.max_requests,
              args.target_result_bytes, pilot_answer_token_cap=args.pilot_answer_token_cap,
              main_answer_token_cap_factor=args.main_answer_token_cap_factor,
              await_final_wording=args.await_final_wording)
