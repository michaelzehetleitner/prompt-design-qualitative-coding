"""Codes per prompt in the study: for each dataset (and, in Persuasion for Good, each speaker role) the number of
codes asked and, at each level of the number of codes per prompt, how many prompts one text gets and how many
codes each of them asks. Computed with the study's own selection and prompt builder; no text leaves this module.

Run with --write PATH to refresh the file the preregistration falls back to on a machine without the original
data. Exit status 3 means the original data is not on this machine.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from quali_coding.preregistration import conditions
from quali_coding.preregistration.study_contract import Condition, grouping_levels
from quali_coding.preregistration.text_lengths import ABSENT, MODULES, ROOTS, SEED, available

FIELDS = ("dataset", "role", "codes", "topics", "level", "prompts", "sizes")


def size_rows() -> list[dict]:
    rows = []
    for name, module in MODULES.items():
        targets, questions, _ = module.select_inputs(ROOTS[name], SEED)
        seen = set()
        for target in targets:
            role = target.get("role") or ""
            if role in seen:
                continue
            seen.add(role)
            asked = [q for q in questions if not role or q.get("role") in (None, role)]
            topics = len({q["topic"] for q in asked if q.get("topic")})
            for level in grouping_levels():
                requests = list(conditions.requests_for(target, questions, Condition(True, True, True, level), SEED))
                sizes = [len(r.question_ids) for r in requests]
                rows.append({"dataset": name, "role": role, "codes": sum(sizes), "topics": topics, "level": level,
                             "prompts": len(requests), "sizes": "/".join(map(str, sizes))})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, help="Also write the rows to this CSV file")
    args = parser.parse_args()
    if not available():
        print("The original datasets are not on this machine.", file=sys.stderr)
        sys.exit(ABSENT)
    rows = size_rows()
    if args.write:
        with args.write.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(rows))


if __name__ == "__main__":
    main()
