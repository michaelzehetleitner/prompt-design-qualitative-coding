"""Words per text unit in the original texts the study's selection rules admit, as aggregate numbers only.

A word is a whitespace-separated token of the text exactly as the study passes it on (str.split()),
so speaker labels and time marks in interview transcripts count as words. No text leaves this module.

Run with --write PATH to refresh the statistics file the preregistration falls back to on a machine
without the original data. Exit status 3 means the original data is not on this machine.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

from quali_coding.dataset_adapters import persuasion_for_good as persuasion_native
from quali_coding.paths import CODEBOOK_DIR, DATA_DIR
from quali_coding.preregistration import civic, goemotions, persuasion, quali_trends

SEED = 20261121  # sample_seed in _targets.R
ROOTS = {
    "quali_trends": DATA_DIR / "datasets" / "Quali_Trends",
    "civic": DATA_DIR / "datasets" / "Civic",
    "persuasion": DATA_DIR / "datasets" / "Persuasion_for_Good",
    "goemotions": DATA_DIR / "datasets" / "GoEmotions",
}
MODULES = {"quali_trends": quali_trends, "civic": civic, "persuasion": persuasion, "goemotions": goemotions}
FIELDS = ("dataset", "unit", "texts", "p10", "median", "mean", "p90")
ABSENT = 3


def words(text: str) -> int:
    return len(text.split())


def _whole(x: float) -> int:
    return int(x + 0.5)  # half up; counts are positive


def describe(counts: list[int]) -> dict:
    # Percentiles as R's default quantile (type 7); all numbers rounded to whole words.
    deciles = statistics.quantiles(counts, n=10, method="inclusive")
    return {"texts": len(counts), "p10": _whole(deciles[0]), "median": _whole(statistics.median(counts)),
            "mean": _whole(statistics.fmean(counts)), "p90": _whole(deciles[8])}


def available() -> bool:
    return all(root.is_dir() for root in ROOTS.values()) and (CODEBOOK_DIR / "study").is_dir()


def _evaluation_texts(dataset: str) -> list[dict]:
    targets, _, audit = MODULES[dataset].select_inputs(ROOTS[dataset], SEED)
    # The same guard as the original import: no invented rehearsal texts.
    if audit.get("synthetic") or any(t["cluster_id"].startswith(("fictional-", "t3_synthetic_")) for t in targets):
        raise ValueError(f"{dataset}: the original data directory holds invented rehearsal texts")
    return targets


def statistics_rows() -> list[dict]:
    rows = []
    units = {"quali_trends": "interview", "civic": "report", "goemotions": "comment"}
    for dataset, unit in units.items():
        rows.append({"dataset": dataset, "unit": unit,
                     **describe([words(t["text"]) for t in _evaluation_texts(dataset)])})
    sentences = _evaluation_texts("persuasion")
    rows.append({"dataset": "persuasion", "unit": "sentence", **describe([words(t["text"]) for t in sentences])})
    # Whole dialogue: every sentence of each dialogue that supplies at least one evaluation sentence.
    dialogues = {t["cluster_id"] for t in sentences}
    totals = [sum(words(u["text"] or "") for u in group["units"])
              for group in persuasion_native.iter_groups(ROOTS["persuasion"]) if group["id"] in dialogues]
    if len(totals) != len(dialogues):
        raise ValueError("Not every Persuasion evaluation dialogue was found in the workbook")
    rows.append({"dataset": "persuasion", "unit": "dialogue", **describe(totals)})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, help="Also write the statistics to this CSV file")
    args = parser.parse_args()
    if not available():
        print("The original datasets are not on this machine.", file=sys.stderr)
        sys.exit(ABSENT)
    rows = statistics_rows()
    if args.write:
        with args.write.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(rows))


if __name__ == "__main__":
    main()
