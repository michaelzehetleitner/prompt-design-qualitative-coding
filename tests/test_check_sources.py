"""The source check on invented dataset folders; the real data folders are never used here."""
from hashlib import sha256
import json
import shutil

import pytest

from quali_coding.preregistration import text_lengths
from quali_coding.preregistration.check_sources import FOLDERS, main

# The files the original import opens, written out here independently of the module under test.
DATASETS = {
    "GoEmotions": ["goemotions/data/emotions.txt", *(f"goemotions/data/full_dataset/goemotions_{i}.csv"
                                                     for i in (1, 2, 3)), "README.md"],
    "Civic": ["gold/Konsens.xlsx", "gold/Reliability.xlsx"],
    "Persuasion_for_Good": ["data/AnnotatedData/300_dialog.xlsx", "LICENSE"],
    "Quali_Trends": ["gold/kodierung_konsens.xlsx", "gold/kodierung_rater_a.xlsx", "gold/kodierung_rater_b.xlsx",
                     "interviews/ID_1_extrahiert.docx", "interviews/ID_2_extrahiert.docx",
                     "interviews/Trainingsinterviews/ID_3_extrahiert.docx",
                     "interviews/~$ID_1_extrahiert.docx"],  # an Office lock file is not an interview
}
PRIVATE = ["civic-example-reports.csv", "persuasion-exclusions.sha256"]
CODEBOOK = ["rating_contract.json", *(f"study/{name}.json" for name in
                                      ("quali-trends", "civic-identity", "goemotions", "persuasion-for-good"))]


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.delenv("QUALI_DATASET_DIR", raising=False)
    for folder, names in DATASETS.items():
        for name in names:
            _write(tmp_path / "data" / "datasets" / folder / name, f"invented {folder}/{name}")
    for name in PRIVATE:
        _write(tmp_path / "data" / "preregistration" / "private" / name, f"invented {name}")
    for name in CODEBOOK:
        _write(tmp_path / "codebook" / name, "{}")
    persuasion = tmp_path / "data" / "datasets" / "Persuasion_for_Good"
    _write(persuasion / "SHA256SUMS", "".join(f"{sha256((persuasion / name).read_bytes()).hexdigest()}  {name}\n"
                                              for name in DATASETS["Persuasion_for_Good"]))
    return tmp_path


def _run(base, capsys):
    status = main(["--data-dir", str(base / "data" / "datasets"), "--codebook-dir", str(base / "codebook")])
    return status, json.loads(capsys.readouterr().out)


def test_complete_folders_pass_with_counts_sizes_and_checksums(base, capsys):
    status, summary = _run(base, capsys)
    assert status == 0 and summary["ok"]
    datasets = summary["datasets"]
    assert list(datasets) == ["quali_trends", "civic", "goemotions", "persuasion"]
    assert all(d["ok"] and not d["missing"] for d in datasets.values())
    goemotions = base / "data" / "datasets" / "GoEmotions"
    assert datasets["goemotions"]["files"] == 5
    assert datasets["goemotions"]["bytes"] == sum((goemotions / n).stat().st_size for n in DATASETS["GoEmotions"])
    assert len(datasets["goemotions"]["required"]) == 5
    assert datasets["civic"]["required"][1]["path"].endswith("preregistration/private/civic-example-reports.csv")
    assert datasets["quali_trends"]["interviews"] == {
        "main": 2, "training": 1, "total": 3, "legacy_names": 0, "duplicate_ids": [], "expected_by_code": None}
    checksums = datasets["persuasion"]["checksums"]
    assert (checksums["listed"], checksums["matched"], checksums["files_not_listed"]) == (2, 2, 0)
    assert checksums["mismatched"] == checksums["missing"] == checksums["required_not_listed"] == []
    assert datasets["civic"]["checksums"] is None


def test_one_missing_file_is_named_and_fails(base, capsys):
    missing = base / "data" / "datasets" / "GoEmotions" / "goemotions/data/full_dataset/goemotions_2.csv"
    missing.unlink()
    status, summary = _run(base, capsys)
    assert status == 1 and not summary["ok"]
    assert summary["datasets"]["goemotions"]["missing"] == [str(missing.resolve())]
    assert [name for name, d in summary["datasets"].items() if not d["ok"]] == ["goemotions"]


def test_one_wrong_checksum_is_named_and_fails(base, capsys):
    workbook = base / "data" / "datasets" / "Persuasion_for_Good" / "data/AnnotatedData/300_dialog.xlsx"
    workbook.write_text("changed after the checksums were recorded", encoding="utf-8")
    status, summary = _run(base, capsys)
    persuasion = summary["datasets"]["persuasion"]
    assert status == 1 and not persuasion["ok"] and not persuasion["missing"]
    assert persuasion["checksums"]["mismatched"] == ["data/AnnotatedData/300_dialog.xlsx"]
    assert persuasion["checksums"]["matched"] == 1


def test_exclusion_list_may_sit_in_the_dataset_folder_but_one_is_required(base, capsys):
    private = base / "data" / "preregistration" / "private" / "civic-example-reports.csv"
    private.unlink()
    local = base / "data" / "datasets" / "Civic" / "example-sources.csv"
    _write(local, "invented")
    status, summary = _run(base, capsys)
    assert status == 0 and summary["datasets"]["civic"]["required"][1]["path"] == str(local.resolve())
    local.unlink()
    status, summary = _run(base, capsys)
    assert status == 1
    assert summary["datasets"]["civic"]["missing"] == [f"{local.resolve()} or {private.resolve()}"]


def test_quali_trends_folder_follows_the_environment_override(base, capsys, monkeypatch):
    moved = base / "elsewhere" / "QT"
    shutil.move(base / "data" / "datasets" / "Quali_Trends", moved)
    status, summary = _run(base, capsys)
    assert status == 1 and not summary["datasets"]["quali_trends"]["root_exists"]
    monkeypatch.setenv("QUALI_DATASET_DIR", str(moved))
    status, summary = _run(base, capsys)
    quali_trends = summary["datasets"]["quali_trends"]
    assert status == 0 and quali_trends["root"] == str(moved.resolve())
    assert quali_trends["root_from"] == "QUALI_DATASET_DIR"


def test_folders_the_import_would_refuse_fail(base, capsys):
    interviews = base / "data" / "datasets" / "Quali_Trends" / "interviews"
    _write(interviews / "Trainingsinterviews" / "ID_2_extrahieren.docx", "invented")
    _write(base / "data" / "datasets" / "Civic" / "fixture-manifest.json", "{}")
    status, summary = _run(base, capsys)
    assert status == 1
    assert summary["datasets"]["quali_trends"]["interviews"]["duplicate_ids"] == ["2"]
    assert summary["datasets"]["quali_trends"]["interviews"]["legacy_names"] == 1
    assert summary["datasets"]["civic"]["rehearsal_markers_present"][0].endswith("Civic/fixture-manifest.json")


def test_dataset_folders_are_those_of_the_text_statistics():
    assert FOLDERS == {name: root.name for name, root in text_lengths.ROOTS.items()}


def _inputs(base, capsys, dataset):
    status = main(["--data-dir", str(base / "data" / "datasets"), "--codebook-dir", str(base / "codebook"),
                   "--inputs", dataset])
    captured = capsys.readouterr()
    return status, json.loads(captured.out) if status == 0 else captured.err


def test_inputs_list_the_folder_and_exactly_the_files_the_import_opens(base, capsys):
    datasets, codebook = base / "data" / "datasets", base / "codebook"
    private = base / "data" / "preregistration" / "private"
    expected = {
        "goemotions": [datasets / "GoEmotions" / name for name in DATASETS["GoEmotions"][:4]]
        + [codebook / "study/goemotions.json"],
        "civic": [datasets / "Civic" / "gold/Konsens.xlsx", private / "civic-example-reports.csv",
                  datasets / "Civic" / "gold/Reliability.xlsx", codebook / "study/civic-identity.json"],
        "persuasion": [datasets / "Persuasion_for_Good" / "data/AnnotatedData/300_dialog.xlsx",
                       private / "persuasion-exclusions.sha256", codebook / "study/persuasion-for-good.json"],
        # The workbooks, the rating contract, the codebook, then the interviews; not the Office lock file.
        "quali_trends": [datasets / "Quali_Trends" / name for name in DATASETS["Quali_Trends"][:3]]
        + [codebook / "rating_contract.json", codebook / "study/quali-trends.json"]
        + [datasets / "Quali_Trends" / name for name in DATASETS["Quali_Trends"][3:6]],
    }
    for dataset, files in expected.items():
        status, listing = _inputs(base, capsys, dataset)
        assert status == 0
        assert listing == {"root": str((datasets / FOLDERS[dataset]).resolve()),
                           "files": [str(path.resolve()) for path in files]}
    # Civic's own prompt examples are opened when present, so then they count.
    examples = datasets / "Civic" / "prompt-examples.json"
    _write(examples, "{}")
    status, listing = _inputs(base, capsys, "civic")
    assert status == 0 and listing["files"][-1] == str(examples.resolve())


def test_inputs_refuse_a_missing_file_or_a_rehearsal_folder_and_follow_the_override(base, capsys, monkeypatch):
    missing = base / "data" / "datasets" / "GoEmotions" / "goemotions/data/emotions.txt"
    missing.unlink()
    status, message = _inputs(base, capsys, "goemotions")
    assert status == 1 and f"missing {missing.resolve()}" in message
    _write(base / "data" / "datasets" / "Civic" / "fixture-manifest.json", "{}")
    status, message = _inputs(base, capsys, "civic")
    assert status == 1 and message.startswith("civic:") and "rehearsal marker" in message
    moved = base / "elsewhere" / "QT"
    shutil.move(base / "data" / "datasets" / "Quali_Trends", moved)
    status, message = _inputs(base, capsys, "quali_trends")
    assert status == 1 and "no folder" in message
    monkeypatch.setenv("QUALI_DATASET_DIR", str(moved))
    status, listing = _inputs(base, capsys, "quali_trends")
    assert status == 0 and listing["root"] == str(moved.resolve())
    assert all(path.startswith(str(moved.resolve())) for path in listing["files"][:3])
