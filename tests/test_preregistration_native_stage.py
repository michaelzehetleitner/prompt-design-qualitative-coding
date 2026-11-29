import json
import re
from zipfile import ZipFile

import pytest

from quali_coding.dataset_adapters import persuasion_for_good
from quali_coding.paths import CODEBOOK_DIR
from quali_coding.preregistration import civic, collection_policy, goemotions, persuasion, quali_trends
from quali_coding.preregistration.stage_import import stage
from study_common.coder_stage_io import artifact, write_record
from quali_coding.preregistration.conditions import shared_opening
from quali_coding.preregistration.stage_usage import usage
from quali_coding.preregistration.synthetic_xlsx import write_xlsx


def _policy_with_gate(tmp_path, monkeypatch, gate: str) -> None:
    # A copy of the study settings whose release gate the test sets.
    text = collection_policy.POLICY_FILE.read_text(encoding="utf-8")
    text, count = re.subn(r"(?m)^Preregistration-Published:.*$", f"Preregistration-Published: {gate}".rstrip(), text)
    assert count == 1
    policy = tmp_path / "collection_policy.dcf"
    policy.write_text(text, encoding="utf-8")
    monkeypatch.setattr(collection_policy, "POLICY_FILE", policy)


@pytest.fixture
def gate_on(tmp_path, monkeypatch):
    # The original-layout path runs on invented folders, as if the preregistration were published.
    _policy_with_gate(tmp_path, monkeypatch, "https://osf.io/abcde 2026-01-15")


def test_original_import_refuses_while_the_preregistration_is_unpublished(tmp_path, monkeypatch):
    _policy_with_gate(tmp_path, monkeypatch, "")
    monkeypatch.setattr(persuasion, "select_inputs", lambda *args, **kwargs: pytest.fail("The source was read"))
    root, output = tmp_path / "native", tmp_path / "selected.json"
    root.mkdir()
    with pytest.raises(ValueError, match="Preregistration-Published"):
        stage("persuasion", "original", output, root=root)
    assert not output.exists()


def test_goemotions_rehearsal_is_reproducible_and_identifies_both_sample_sizes(tmp_path):
    paths = [tmp_path / name for name in ("first.zip", "second.zip")]
    for archive in paths:
        stage("goemotions", "fixture", archive)
    assert paths[0].read_bytes() == paths[1].read_bytes()
    output = tmp_path / "selected.json"
    stage("goemotions", "import", output, paths[0], 42)
    selected = json.loads(output.read_text())
    assert selected["data_origin"] == "synthetic"
    assert selected["audit"]["neutral_target"] == 8
    assert selected["audit"]["production_targets"] == {"per_emotion": 80, "neutral": 500}


def test_native_workbook_uses_original_examples_and_retains_source_origin(tmp_path, monkeypatch, gate_on):
    if not (CODEBOOK_DIR / "study" / "persuasion-for-good.json").is_file():
        pytest.skip("Original-layout selection uses the study codebook, which is available only in the project.")
    # A tiny, invented workbook exercises the original-layout path without distributing any source corpus.
    source = tmp_path / "input"
    rows = [
        ["", "B2", "B4", "Turn", "Unit", "er_label_1", "ee_label_1", "er_label_2", "ee_label_2"],
        ["", "dialog001", "0", "0", "May I ask about your printing club?", "greeting", "", "", ""],
        ["", "dialog001", "1", "0", "It meets on a Thursday.", "", "other", "", ""],
    ]
    write_xlsx(source / persuasion_for_good._FILE, {"Sheet1": rows})
    # Invented exclusion fingerprints stand in for the private list of example dialogues.
    monkeypatch.setattr(persuasion, "_example_dialogue_hashes",
                        lambda root: tuple(f"{i:064x}" for i in range(persuasion._EXAMPLE_DIALOGUE_COUNT)))
    output = tmp_path / "selected.json"
    stage("persuasion", "original", output, root=source, seed=12)
    selected = json.loads(output.read_text())
    assert selected["data_origin"] == "real" and selected["audit"]["seed"] == 12
    assert selected["audit"]["selected_by_role"] == {"persuader": 1, "persuadee": 1}
    assert all(isinstance(q["example_source"], dict) for q in selected["questions"])


def test_original_goemotions_uses_production_default_neutral_draw(tmp_path, monkeypatch, gate_on):
    # This checks argument routing without constructing thousands of comments or reading participant text.
    def select(root, seed, *, emotion_target=goemotions.EMOTION_TARGET, neutral_target=goemotions.NEUTRAL_TARGET):
        assert root == tmp_path and seed == 7
        return ([{"target_id": "t", "cluster_id": "source-group"}], [],
                {"neutral_target": neutral_target, "emotion_target": emotion_target})

    monkeypatch.setattr(goemotions, "select_inputs", select)
    output = tmp_path / "selected.json"
    stage("goemotions", "original", output, root=tmp_path, seed=7)
    selected = json.loads(output.read_text())
    assert selected["data_origin"] == "real"
    assert selected["audit"]["neutral_target"] == 500 and selected["audit"]["emotion_target"] == 80
    stage("goemotions", "original", output, root=tmp_path, seed=7, neutral_target=7)
    audit = json.loads(output.read_text())["audit"]
    assert audit["neutral_target"] == 7 and audit["production_targets"] == {"per_emotion": 80, "neutral": 7}


def test_goemotions_neutral_draw_follows_the_supplied_study_value_outside_the_rehearsal(tmp_path, gate_on):
    archive, output, root = tmp_path / "native.zip", tmp_path / "selected.json", tmp_path / "native"
    stage("goemotions", "fixture", archive)
    # The rehearsal draws its own eight neutral comments and records the study value it was given.
    stage("goemotions", "import", output, archive, neutral_target=9)
    audit = json.loads(output.read_text())["audit"]
    assert audit["neutral_target"] == audit["selected_by_stratum"]["neutral"] == 8
    assert audit["production_targets"] == {"per_emotion": 80, "neutral": 9}
    # An original import requires the study value. The invented source has twelve eligible neutral comments.
    goemotions.generate_source(root)
    for supplied, required in ((None, 500), (13, 13)):
        with pytest.raises(ValueError, match=f"Neutral pool has 12 eligible comments, below the required {required}"):
            stage("goemotions", "original", tmp_path / "original.json", root=root, neutral_target=supplied)
    with pytest.raises(ValueError, match="rehearsal data"):
        stage("goemotions", "original", tmp_path / "original.json", root=root, neutral_target=12)
    with pytest.raises(ValueError, match="positive integer"):
        stage("goemotions", "import", output, archive, neutral_target=0)
    with pytest.raises(ValueError, match="only to GoEmotions"):
        stage("civic", "import", output, archive, neutral_target=500)


@pytest.mark.parametrize("dataset,module", [
    ("goemotions", goemotions), ("persuasion", persuasion), ("quali-trends", quali_trends), ("civic", civic),
])
def test_direct_rehearsal_source_cannot_be_published_as_real(dataset, module, tmp_path, gate_on):
    root = tmp_path / "native"
    module.generate_source(root)
    output = tmp_path / "selected.json"
    with pytest.raises(ValueError, match="rehearsal data|Neutral pool"):
        stage(dataset, "original", output, root=root)
    assert not output.exists()


def test_manifest_and_source_options_fail_before_replacing_selection(tmp_path, gate_on):
    archive = tmp_path / "fixture.zip"
    stage("persuasion", "fixture", archive)
    output = tmp_path / "selected.json"
    output.write_text("previous complete selection")
    with ZipFile(archive) as z:
        files = {name: z.read(name) for name in z.namelist()}
        z.extractall(tmp_path / "unpacked")
    with pytest.raises(ValueError, match="rehearsal manifest"):
        stage("persuasion", "original", output, root=tmp_path / "unpacked")
    with pytest.raises(ValueError, match="manifest must identify"):
        stage("civic", "import", output, archive)
    original_member = next(n for n in files if n.endswith(".xlsx"))
    files[original_member] += b"changed"
    damaged = tmp_path / "damaged.zip"
    with ZipFile(damaged, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    with pytest.raises(ValueError, match="differs from its fixture manifest"):
        stage("persuasion", "import", output, damaged)
    with pytest.raises(ValueError, match="--root"):
        stage("persuasion", "original", output)
    with pytest.raises(ValueError, match="--archive"):
        stage("persuasion", "import", output)
    with pytest.raises(ValueError, match="only for rehearsal"):
        stage("persuasion", "original", output, archive, root=tmp_path)
    assert output.read_text() == "previous complete selection"


def test_usage_counts_actual_requests_by_speaker_and_counts_each_target_once(tmp_path):
    prompts, result = tmp_path / "requests.jsonl.gz", tmp_path / "usage.json"
    with artifact(prompts) as out:
        for role, target, ids in [("persuader", "a", ["x", "y"]), ("persuader", "a", ["z"]),
                                  ("persuadee", "b", ["p"]), (None, "c", ["q"])]:
            record = {"messages": [{"content": f"{shared_opening()}\n\n# Task {target}"}, {"content": "x"}],
                      "condition_id": "one", "target_id": target, "question_ids": ids, "schema": {}}
            write_record(out, {**record, "speaker_role": role} if role else record)
    usage(prompts, result)
    data = json.loads(result.read_text())
    roles = data["by_role"]
    assert list(roles) == ["all", "persuadee", "persuader"]
    assert [roles["persuader"][k] for k in ["requests", "judgments", "targets"]] == [2, 3, 1]
    assert all(sum(r[key] for r in roles.values()) == data["total"][key] for key in data["total"])
