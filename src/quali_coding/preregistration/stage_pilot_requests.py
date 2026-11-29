"""Select one unsent Batch API pilot from the four synthetic request archives.

The output holds the selected study requests themselves, in pilot order; the shared batch code builds and writes
the provider lines when the pilot is sent (send_batches.py). Sizes are measured on exactly those lines."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from quali_coding.providers.batch_format import BatchLines
from study_common.coder_common import sha256_text
from study_common.coder_stage_io import artifact, records, write_record
from .study_contract import conditions


DATASETS = ("goemotions", "civic", "persuasion", "quali-trends")


def _requests(archives):
    for dataset, path in zip(DATASETS, archives, strict=True):
        count = 0
        for row in records(path):
            if row.get("data_origin") != "synthetic":
                raise ValueError(f"The pilot requires explicitly synthetic requests throughout {dataset}")
            yield dataset, row
            count += 1
        if not count:
            raise ValueError(f"Empty pilot source for {dataset}")


def _select(archives, lines, pilot_count, grouping_levels):
    design = {c.id: c for c in conditions(grouping_levels)}
    groups = {d: defaultdict(list) for d in DATASETS}
    seen = set()
    longest = {}
    for dataset, row in _requests(archives):
        key, setting = row.get("id"), row.get("condition_id")
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("Pilot sources must contain unique, nonempty request IDs")
        if setting not in design:
            raise ValueError(f"Unregistered pilot condition in {dataset}")
        seen.add(key)
        groups[dataset][setting].append(key)
        condition = design[setting]
        if dataset == "quali-trends" and condition.quote and condition.reasoning:
            # A stable ID breaks ties in rendered UTF-8 byte length.
            candidate = (len(lines.line(row)), key)
            longest[setting] = max(longest.get(setting, (0, "")), candidate)
    if not len(longest) <= pilot_count <= len(seen):
        raise ValueError("The requested pilot count cannot fit the reserved prompts or exceeds available requests")

    selected = [longest[setting][1] for setting in sorted(longest)]
    reserved = set(selected)
    dataset_counts = Counter({"quali-trends": len(reserved)})
    cell_counts = Counter({("quali-trends", setting): 1 for setting in longest})
    # Within each dataset, use a different stable tie order for equally filled
    # conditions. Rank requests independently of any model answer or human rating.
    for dataset, cells in groups.items():
        ranked = {}
        for setting in sorted(cells, key=lambda s: sha256_text(f"{dataset}/{s}")):
            available = (key for key in cells[setting] if key not in reserved)
            keys = sorted(available, key=sha256_text, reverse=True)
            if keys:
                ranked[setting] = keys
        groups[dataset] = ranked

    while len(selected) < pilot_count:
        dataset = min((d for d in DATASETS if groups[d]), key=lambda d: dataset_counts[d])
        cells = groups[dataset]
        setting = min(cells, key=lambda s: cell_counts[dataset, s])
        selected.append(cells[setting].pop())
        dataset_counts[dataset] += 1
        cell_counts[dataset, setting] += 1
        if not cells[setting]:
            del cells[setting]
    return selected


def build(output: Path, model: str, reasoning_effort: str, pilot_count: int,
          max_upload_bytes: int, archives: list[Path], grouping_levels: list[str] | None = None, *,
          answer_token_cap: int) -> None:
    if len(archives) != len(DATASETS):
        raise ValueError("Expected archives in GoEmotions, Civic, Persuasion and Quali-Trends order")
    if not 1 <= pilot_count <= 50_000 or not 1 <= max_upload_bytes <= 200_000_000:
        raise ValueError("Pilot count or byte cap lies outside the Batch API file limits")
    if output.suffix == ".gz":
        raise ValueError("The pilot output must be uncompressed JSONL")
    lines = BatchLines(model, reasoning_effort, answer_token_cap)
    selected = _select(archives, lines, pilot_count, grouping_levels)
    wanted = set(selected)
    chosen = {}
    total_bytes = 0
    for _, row in _requests(archives):
        key = row["id"]
        if key in wanted:
            if key in chosen:
                raise ValueError("A selected pilot request appeared twice while rendering")
            total_bytes += len(lines.line(row))
            if total_bytes > max_upload_bytes:
                raise ValueError("The complete pilot exceeds the configured upload byte cap")
            chosen[key] = row
    if chosen.keys() != wanted:
        raise ValueError("Selected pilot requests disappeared while rendering")
    with artifact(output) as out:
        for key in selected:
            write_record(out, chosen[key])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("model")
    parser.add_argument("reasoning_effort")
    parser.add_argument("pilot_count", type=int)
    parser.add_argument("max_upload_bytes", type=int)
    parser.add_argument("archives", type=Path, nargs=4, help="GoEmotions, Civic, Persuasion, Quali-Trends")
    parser.add_argument("--grouping-levels", nargs="+", help="Registered question-grouping levels, in order")
    parser.add_argument("--answer-token-cap", type=int, required=True, help="The pilot's answer cap per request")
    args = parser.parse_args()
    build(args.output, args.model, args.reasoning_effort, args.pilot_count, args.max_upload_bytes, args.archives,
          args.grouping_levels, answer_token_cap=args.answer_token_cap)
