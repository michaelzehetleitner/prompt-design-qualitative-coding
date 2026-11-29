"""The rehearsal selects invented cases without opening the study codebooks in codebook/study/."""
import json
from pathlib import Path

import pytest

from quali_coding.paths import CODEBOOK_DIR
from quali_coding.preregistration.stage_import import stage


@pytest.mark.parametrize("dataset", ["civic", "quali_trends", "goemotions", "persuasion"])
def test_rehearsal_selects_cases_without_opening_the_original_guide(tmp_path, monkeypatch, dataset):
    open_path = Path.open
    study_codebooks = CODEBOOK_DIR / "study"

    def sealed_open(path, *args, **kwargs):
        if path.resolve().is_relative_to(study_codebooks.resolve()):
            pytest.fail("Synthetic mode opened an original source guide")
        return open_path(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", sealed_open)
    archive = tmp_path / "native.zip"
    output = tmp_path / "selected.json"
    stage(dataset, "fixture", archive)
    stage(dataset, "import", output, archive)
    sample = json.loads(output.read_text())
    assert sample["data_origin"] == "synthetic" and sample["targets"] and sample["questions"]
