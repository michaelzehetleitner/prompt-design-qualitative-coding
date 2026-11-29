"""Emit exact model inputs for each selected target and registered condition.

With --frozen, the prompts must match the registered freeze value of the dataset (prompt_hashes.py): the
number of requests and the SHA-256 value over their ids. If they differ, the stage stops and publishes no file.
"""
import argparse
import json
from pathlib import Path

from .conditions import conditions, requests_for
from .prompt_hashes import freeze_value, registered
from study_common.coder_stage_io import artifact, write_record


def render(selected: Path, output: Path, seed: int, grouping_levels: list[str] | None = None,
           frozen: Path | None = None, dataset: str | None = None) -> None:
    if frozen is not None and not dataset:
        raise ValueError("A check against the registered prompts (--frozen) needs the dataset name (--dataset)")
    sample = json.loads(selected.read_text(encoding="utf-8"))
    ids = []
    with artifact(output) as out:
        for target in sample["targets"]:
            for condition in conditions(grouping_levels):
                for req in requests_for(target, sample["questions"], condition, seed):
                    record = {"id": req.id, "data_origin": sample["data_origin"],
                              "condition_id": condition.id, "target_id": target["target_id"],
                              "question_ids": req.question_ids, "messages": req.messages, "schema": req.schema}
                    # The usage count groups requests by speaker role; the plain-text prompt is not read back.
                    if "role" in target:
                        record["speaker_role"] = target["role"]
                    write_record(out, record)
                    ids.append(req.id)
        # Checked inside the block: an error here leaves the output unpublished.
        if frozen is not None:
            found, expected = freeze_value(ids), registered(frozen, dataset)
            if found != expected:
                raise ValueError(f"The prompts of {dataset} differ from the registered ones in {frozen}: "
                                 f"expected {expected[0]} requests with SHA-256 {expected[1]}, "
                                 f"found {found[0]} requests with SHA-256 {found[1]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("selected", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("seed", type=int)
    p.add_argument("--grouping-levels", nargs="+", help="Registered question-grouping levels, in order")
    p.add_argument("--frozen", type=Path, help="CSV with the registered number of requests and SHA-256 per dataset")
    p.add_argument("--dataset", help="Dataset name as in the --frozen file")
    args = p.parse_args()
    render(args.selected, args.output, args.seed, args.grouping_levels, args.frozen, args.dataset)
