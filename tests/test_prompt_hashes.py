"""The freeze value of the generated prompts and the prompt stage's check against it, on invented texts."""
import csv
import json

import pytest

from quali_coding.preregistration import stage_prompts
from quali_coding.preregistration.prompt_hashes import FIELDS, freeze_value, registered
from study_common.coder_stage_io import records


def _selected(tmp_path):
    target = {"dataset": "goemotions", "cluster_id": "tree", "target_id": "leaf",
              "text": "An invented target.", "references": {"joy": "Yes", "grief": "No"}}
    questions = [{"id": k, "definition": k, "example": "Invented " + k} for k in target["references"]]
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps({"data_origin": "synthetic", "dataset": "goemotions",
                                    "targets": [target], "questions": questions}))
    return selected


def _freeze_file(path, rows):
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_freeze_value_does_not_depend_on_order():
    ids = ["c", "a", "b"]
    assert freeze_value(ids) == freeze_value(sorted(ids)) == freeze_value(reversed(ids))
    assert freeze_value(ids)[0] == 3
    assert freeze_value(ids) != freeze_value(["a", "b"])


def test_registered_needs_exactly_one_row(tmp_path):
    row = {"dataset": "civic", "requests": 2, "sha256": "0" * 64}
    assert registered(_freeze_file(tmp_path / "one.csv", [row]), "civic") == (2, "0" * 64)
    with pytest.raises(ValueError, match="exactly one row"):
        registered(_freeze_file(tmp_path / "none.csv", [row]), "goemotions")
    with pytest.raises(ValueError, match="exactly one row"):
        registered(_freeze_file(tmp_path / "two.csv", [row, row]), "civic")


def test_prompts_matching_the_freeze_value_are_written(tmp_path):
    selected = _selected(tmp_path)
    plain = tmp_path / "plain.jsonl.gz"
    stage_prompts.render(selected, plain, 1)
    count, digest = freeze_value(r["id"] for r in records(plain))
    frozen = _freeze_file(tmp_path / "frozen.csv", [{"dataset": "goemotions", "requests": count, "sha256": digest}])
    checked = tmp_path / "checked.jsonl.gz"
    stage_prompts.render(selected, checked, 1, frozen=frozen, dataset="goemotions")
    assert checked.read_bytes() == plain.read_bytes()


def test_prompts_differing_from_the_freeze_value_leave_no_file(tmp_path):
    selected = _selected(tmp_path)
    frozen = _freeze_file(tmp_path / "frozen.csv", [{"dataset": "goemotions", "requests": 64, "sha256": "0" * 64}])
    output = tmp_path / "requests.jsonl.gz"
    with pytest.raises(ValueError, match="differ from the registered"):
        stage_prompts.render(selected, output, 1, frozen=frozen, dataset="goemotions")
    assert not output.exists()
    assert set(tmp_path.iterdir()) == {selected, frozen}  # no leftover temporary file either
    with pytest.raises(ValueError, match="--dataset"):
        stage_prompts.render(selected, output, 1, frozen=frozen)
