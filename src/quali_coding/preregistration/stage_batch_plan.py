"""Measure candidate Batch API file sizes offline against the actual synthetic requests."""
import argparse
from pathlib import Path

from quali_coding.providers.batch_format import BATCH_ENDPOINT, BatchLines
from study_common.coder_stage_io import artifact, records, write_record


def measure(prompts: Path, output: Path, model: str, reasoning_effort: str,
            candidates: list[int], max_bytes: int, *, answer_token_cap: int,
            requests_per_upload_file: int | None = None) -> None:
    """Candidate sizes, or the main run's layout: its fixed requests per upload file (Main-Requests-Per-Upload-File)
    with its fixed answer cap (Main-Answer-Token-Cap), which send_batches.py main checks against the settings."""
    lines = BatchLines(model, reasoning_effort, answer_token_cap)
    if requests_per_upload_file is not None:
        if candidates:
            raise ValueError("Select either the main run's requests per upload file or candidate sizes")
        candidates = [requests_per_upload_file]
    # Published upload limits: https://developers.openai.com/api/docs/guides/batch#rate-limits
    if not candidates or any(not 1 <= size <= 50_000 for size in candidates):
        raise ValueError("Batch sizes must be between 1 and 50,000 requests")
    if not 1 <= max_bytes <= 200_000_000:
        raise ValueError("The uncompressed file limit must be between 1 byte and 200 MB")
    layouts = [{"max_requests": n, "files": 0, "largest_file_bytes": 0} for n in candidates]
    # Each candidate packs the same sequence of requests in its original order.
    counts = [0] * len(layouts)
    sizes = [0] * len(layouts)
    seen = set()
    for request in records(prompts):
        key = request["id"]
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("Batch requests must have unique, nonempty custom IDs")
        seen.add(key)
        length = len(lines.line(request))
        if length > max_bytes:
            raise ValueError(f"One request exceeds the candidate file limit of {max_bytes} bytes")
        for i, layout in enumerate(layouts):
            if counts[i] == 0 or counts[i] == layout["max_requests"] or sizes[i] + length > max_bytes:
                layout["files"] += 1
                counts[i] = sizes[i] = 0
            counts[i] += 1
            sizes[i] += length
            layout["largest_file_bytes"] = max(layout["largest_file_bytes"], sizes[i])
    if not seen:
        raise ValueError("Expected at least one rendered request")
    summary = {"model": model, "reasoning_effort": reasoning_effort, "endpoint": BATCH_ENDPOINT,
               "answer_token_cap": answer_token_cap, "requests": len(seen)}
    if requests_per_upload_file is None:
        summary.update(candidate_file_limit_bytes=max_bytes, candidates=layouts)
    else:
        summary.update(requests_per_upload_file=requests_per_upload_file, upload_limit_bytes=max_bytes,
                       rehearsal_layout=layouts[0])
    with artifact(output) as stream:
        write_record(stream, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompts", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("model")
    parser.add_argument("reasoning_effort")
    parser.add_argument("max_bytes", type=int)
    parser.add_argument("candidates", type=int, nargs="*")
    parser.add_argument("--answer-token-cap", type=int, required=True, help="The answer cap in each request")
    parser.add_argument("--requests-per-upload-file", type=int,
                        help="The main run's requests per upload file, instead of candidate sizes")
    args = parser.parse_args()
    measure(args.prompts, args.output, args.model, args.reasoning_effort, args.candidates, args.max_bytes,
            answer_token_cap=args.answer_token_cap, requests_per_upload_file=args.requests_per_upload_file)
