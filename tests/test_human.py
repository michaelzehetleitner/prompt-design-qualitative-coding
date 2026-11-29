from __future__ import annotations

from pathlib import Path

import pytest

from helpers import make_contract, make_human_workbook, make_transcript
from quali_coding.human import load_human_reference


def read_reference(tmp_path: Path, **kwargs):
    workbook = tmp_path / "human.xlsx"
    make_human_workbook(workbook, **kwargs)
    transcript = make_transcript("105", "B: zunächst niedrig, dann höher.", tmp_path=tmp_path)
    reference = load_human_reference(workbook, transcript=transcript, contract=make_contract(), interview_id="105")
    return transcript, reference


@pytest.mark.parametrize("shared", [False, True])
def test_reference_joins_text_questions_options_and_unchanged_human_answers(tmp_path, shared):
    transcript, reference = read_reference(tmp_path, shared=shared)
    assert reference["interview_id"] == "105"
    assert reference["text"] == transcript.text
    assert len(reference["questions"]) == 2
    first, second = reference["questions"]
    assert first["question"] == "Kompetenz: Trend?"
    assert first["answer_options"] == ["Increase", "Missing"]
    assert first["human_answer"] == "Increase"
    assert first["supporting_quote"] == "  B: zunächst niedrig, dann höher.\n"
    assert first["notes"] == "Unverändert: äöü"
    assert first["source_row"] == 2
    assert second["human_answer"] == "Missing"
    assert second["supporting_quote"] == ""
    assert len(reference["reference_source"]["sha256"]) == 64


@pytest.mark.parametrize("metadata", [
    {"contract_version": "wrong"}, {"schema_version": "wrong"},
    {"reviewer": ""}, {"interviews": "999"},
])
def test_rejects_wrong_reference_metadata(tmp_path, metadata):
    with pytest.raises(ValueError):
        read_reference(tmp_path, metadata=metadata)


@pytest.mark.parametrize("change", ["blank", "unknown_label", "unknown_item", "unknown_aspect", "wrong_display", "duplicate", "incomplete"])
def test_rejects_invalid_or_incomplete_selected_decisions(tmp_path, change):
    rows = [
        ["105", "kompetenz", "Kompetenz", "trend", "Trend", "Increase", "", ""],
        ["105", "begeisterung", "Begeisterung", "trend", "Trend", "Missing", "", ""],
    ]
    if change == "blank": rows[0][5] = ""
    if change == "unknown_label": rows[0][5] = "increase"
    if change == "unknown_item": rows[0][1] = "other"
    if change == "unknown_aspect": rows[0][3] = "other"
    if change == "wrong_display": rows[0][2] = "Other construct"
    if change == "duplicate": rows.append(rows[0][:])
    if change == "incomplete": rows.pop()
    with pytest.raises(ValueError):
        read_reference(tmp_path, rows=rows)


def test_selected_formula_is_rejected_but_other_interview_answer_is_not_read(tmp_path):
    with pytest.raises(ValueError, match="formulas"):
        read_reference(tmp_path, formula_cell="F2")
    _, reference = read_reference(tmp_path, formula_cell="F4")
    assert len(reference["questions"]) == 2


def test_transcript_id_must_match_selected_interview(tmp_path):
    workbook = tmp_path / "human.xlsx"
    make_human_workbook(workbook)
    with pytest.raises(ValueError, match="does not match"):
        load_human_reference(workbook, transcript=make_transcript("999", "B: test", tmp_path=tmp_path), contract=make_contract(), interview_id="105")
