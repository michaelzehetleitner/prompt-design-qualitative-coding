"""Texts available and selected per label in the study's evaluation sets, as counts only.

Available: texts with that label in the pool left after all exclusions. Selected: texts in the drawn
evaluation set. GoEmotions labels follow the emotions file with neutral last; Persuasion for Good
labels follow the codebook per speaker role. No text leaves this module.

Run with --write PATH to refresh the counts file the preregistration falls back to on a machine
without the original data. Exit status 3 means the original data is not on this machine.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from quali_coding.preregistration import goemotions, persuasion
from quali_coding.preregistration.text_lengths import ABSENT, ROOTS, SEED, available

FIELDS = ("dataset", "role", "label", "available", "selected", "position")


def count_rows() -> list[dict]:
    rows = []
    _, _, audit = goemotions.select_inputs(ROOTS["goemotions"], SEED)
    for position, (label, pool) in enumerate(audit["eligible_after_examples"].items(), start=1):
        rows.append({"dataset": "goemotions", "role": "", "label": label, "available": pool,
                     "selected": audit["selected_by_stratum"][label], "position": position})
    _, _, audit = persuasion.select_inputs(ROOTS["persuasion"], SEED)
    for role in persuasion.ROLES:
        pools = audit["eligible_by_role_and_primary"][role]
        for position, (label, pool) in enumerate(pools.items(), start=1):
            rows.append({"dataset": "persuasion", "role": role, "label": label, "available": pool,
                         "selected": audit["selected_by_role_and_primary"][role][label], "position": position})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, help="Also write the counts to this CSV file")
    args = parser.parse_args()
    if not available():
        print("The original datasets are not on this machine.", file=sys.stderr)
        sys.exit(ABSENT)
    rows = count_rows()
    if args.write:
        with args.write.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(rows))


if __name__ == "__main__":
    main()
