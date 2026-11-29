"""The freeze value of the generated prompts: for each dataset the number of requests and one SHA-256 value
over the ids of all requests of all prompt settings. Each request id is itself the SHA-256 of dataset, unit,
text, setting, messages and answer format (conditions.requests_for), so the value changes whenever one
prompt changes. Computed with the study's own selection and prompt builder; no text leaves this module.

Run with --write PATH to refresh the file the preregistration falls back to on a machine without the original
data, and that a run on real data checks its prompts against. Exit status 3 means the original data is not on
this machine.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

FIELDS = ("dataset", "requests", "sha256")
_DIGEST = re.compile(r"[0-9a-f]{64}")


def freeze_value(ids: Iterable[str]) -> tuple[int, str]:
    """The number of request ids and the SHA-256 of the sorted ids, one per line. Sorted, so order does not count."""
    ordered = sorted(ids)
    return len(ordered), hashlib.sha256("\n".join(ordered).encode("utf-8")).hexdigest()


def registered(path: Path, dataset: str) -> tuple[int, str]:
    """The registered number of requests and SHA-256 value of one dataset; a missing or repeated row stops."""
    with Path(path).open(encoding="utf-8", newline="") as source:
        rows = [row for row in csv.DictReader(source) if row.get("dataset") == dataset]
    if len(rows) != 1:
        raise ValueError(f"Expected exactly one row for {dataset} in {path}, found {len(rows)}")
    count, digest = rows[0]["requests"], rows[0]["sha256"]
    if not re.fullmatch(r"0|[1-9][0-9]*", count or "") or not _DIGEST.fullmatch(digest or ""):
        raise ValueError(f"The row for {dataset} in {path} has no count or no SHA-256 value")
    return int(count), digest


def hash_rows() -> list[dict]:
    # Imported here: the prompt stage imports freeze_value and registered without loading the dataset modules.
    from quali_coding.preregistration import conditions
    from quali_coding.preregistration.study_contract import conditions as settings
    from quali_coding.preregistration.text_lengths import MODULES, ROOTS, SEED

    rows = []
    for name, module in MODULES.items():
        targets, questions, _ = module.select_inputs(ROOTS[name], SEED)
        ids = [request.id for target in targets for condition in settings()
               for request in conditions.requests_for(target, questions, condition, SEED)]
        count, digest = freeze_value(ids)
        rows.append({"dataset": name, "requests": count, "sha256": digest})
    return rows


def main() -> None:
    from quali_coding.preregistration.text_lengths import ABSENT, available

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, help="Also write the rows to this CSV file")
    args = parser.parse_args()
    if not available():
        print("The original datasets are not on this machine.", file=sys.stderr)
        sys.exit(ABSENT)
    rows = hash_rows()
    if args.write:
        with args.write.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(rows))


if __name__ == "__main__":
    main()
