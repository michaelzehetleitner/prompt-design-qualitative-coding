"""Texts in the source, excluded before selection, and selected per dataset, as counts only.

Every count comes from the audit of the study's own selection. No text leaves this module.

Run with --write PATH to refresh the counts file the preregistration falls back to on a machine
without the original data. Exit status 3 means the original data is not on this machine.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from quali_coding.preregistration.text_lengths import ABSENT, MODULES, ROOTS, SEED, available

FIELDS = ("dataset", "quantity", "value")


def _audit(dataset: str) -> dict:
    return MODULES[dataset].select_inputs(ROOTS[dataset], SEED)[2]


def count_rows() -> list[dict]:
    qt, civic, ge, pg = (_audit(d) for d in ("quali_trends", "civic", "goemotions", "persuasion"))
    ge_excluded = ge["excluded_before_example_removal"]
    counts = {
        "quali_trends": {
            "source_interviews": qt["interviews"],
            "selected_interviews": qt["selected_targets"],
            "interviews_with_second_rater": qt["interviews_with_rater_b"],
            "example_passages_cut": qt["example_passages_cut"],
            "example_words_cut": qt["example_words_cut"],
            "example_interviews_cut": qt["example_interviews_cut"],
            # Whole percent, half up, as printed.
            "smallest_share_cut_percent": int(100 * qt["example_share_cut_min"] + 0.5),
            "largest_share_cut_percent": int(100 * qt["example_share_cut_max"] + 0.5),
        },
        "civic": {
            "source_reports": civic["source_reports"], "source_people": civic["source_people"],
            "empty_reports": civic["excluded_blank_reports"], "example_reports": civic["excluded_example_reports"],
            "selected_reports": civic["selected_targets"], "selected_people": civic["selected_people"],
        },
        "goemotions": {
            "source_comments": ge["source_comments"],
            "very_unclear": ge_excluded.get("very_unclear", 0),
            "insufficient_votes": ge_excluded.get("insufficient_votes", 0),
            "several_emotions": ge_excluded.get("multiple_qualifying_emotions", 0),
            "example_comments": ge["examples_removed_from_eligible"],
            "remaining_comments": sum(ge["eligible_after_examples"].values()),
            "selected_comments": ge["selected_targets"],
            "selected_threads": ge["selected_threads"],
        },
        "persuasion": {
            "source_sentences": pg["source_sentences"], "source_dialogues": pg["source_dialogues"],
            "example_dialogues": len(pg["excluded_example_dialogues"]),
            "example_sentences": pg["excluded_example_sentences"],
            "remaining_sentences": pg["source_sentences"] - pg["excluded_example_sentences"],
            "remaining_dialogues": pg["eligible_dialogues"],
            "selected_sentences": pg["selected_targets"], "selected_dialogues": pg["selected_dialogues"],
        },
    }
    return [{"dataset": d, "quantity": q, "value": v} for d, by_q in counts.items() for q, v in by_q.items()]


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
