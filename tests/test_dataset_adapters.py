import pytest

from helpers import make_contract, make_docx, make_human_workbook
from quali_coding.dataset_adapters import inspect_dataset, load_group, quali_trends
from quali_coding.dataset_adapters.comparison import normalize_group, normalize_unit
from quali_coding.dataset_adapters.schema import validate_normalized_group


def test_quali_adapter_preserves_rater_status_and_legacy_values(tmp_path, monkeypatch):
    monkeypatch.setattr(quali_trends, "load_contract", make_contract)
    root = tmp_path / "Quali_Trends"
    make_docx(root / "interviews" / "ID_105_extrahieren.docx", ["B: Mehr Freude am Ende."])
    gold = root / "gold"
    gold.mkdir()
    make_human_workbook(gold / "kodierung_konsens.xlsx")
    make_human_workbook(gold / "kodierung_rater_a.xlsx", metadata={"reviewer": "rater_a", "interviews": "999"}, rows=[
        ["105", "kompetenz", "", "trend", "Trend", "increase", "", ""],
        ["105", "begeisterung", "", "trend", "Trend", "missing", "", ""],
    ])
    make_human_workbook(gold / "kodierung_rater_b.xlsx", metadata={"reviewer": "rater_b"}, rows=[
        ["105", "kompetenz", "Kompetenz", "trend", "Trend", "", "", ""],
        ["105", "begeisterung", "Begeisterung", "trend", "Trend", "", "", ""],
    ])

    group = load_group("quali-trends", tmp_path, "105")["group"]
    unit, = group["units"]
    assert unit["text"] == "B: Mehr Freude am Ende."
    assert group["details"]["issue"] == "interview_absent_from_workbook_metadata"
    annotations = {annotation["id"]: annotation for annotation in unit["annotations"]}
    assert annotations["konsens/kompetenz/trend"]["reference"] == "consensus"
    assert annotations["konsens/kompetenz/trend"]["passages"][0]["text"].startswith("  B:")
    assert annotations["rater_a/kompetenz/trend"]["values"] == ["Increase"]
    assert annotations["rater_a/kompetenz/trend"]["details"]["original_fields"]["kodierung"] == "increase"
    assert annotations["rater_a/begeisterung/trend"]["values"] == ["Missing"]
    assert annotations["rater_b/kompetenz/trend"]["values"] is None
    assert inspect_dataset("quali-trends", tmp_path)["answers_by_reference"] == {"consensus": 2, "individual": 2}


def test_quali_adapter_reports_rater_listed_without_decisions(tmp_path, monkeypatch):
    monkeypatch.setattr(quali_trends, "load_contract", make_contract)
    root = tmp_path / "Quali_Trends"
    make_docx(root / "interviews" / "Trainingsinterviews" / "ID_105_extrahiert.docx", ["B: Mehr Freude am Ende."])
    gold = root / "gold"
    gold.mkdir()
    make_human_workbook(gold / "kodierung_konsens.xlsx")
    make_human_workbook(gold / "kodierung_rater_a.xlsx", metadata={"reviewer": "rater_a"})
    rater_b = gold / "kodierung_rater_b.xlsx"
    make_human_workbook(rater_b, metadata={"reviewer": "rater_b"}, rows=[
        ["999", "begeisterung", "Begeisterung", "trend", "Trend", "Missing", "", ""],
    ])

    group = load_group("quali-trends", tmp_path, "105")["group"]
    assert group["details"]["references_without_rows"] == {"rater_b": "gold/kodierung_rater_b.xlsx"}
    unit, = group["units"]
    assert {a["id"] for a in unit["annotations"]} == {
        "konsens/kompetenz/trend", "konsens/begeisterung/trend",
        "rater_a/kompetenz/trend", "rater_a/begeisterung/trend",
    }

    make_human_workbook(rater_b, metadata={"reviewer": "rater_b"}, rows=[
        ["105", "begeisterung", "Begeisterung", "trend", "Trend", "Missing", "", ""],
    ])
    with pytest.raises(ValueError, match="Incomplete human reference: 1 of 2 decisions"):
        load_group("quali-trends", tmp_path, "105")


def test_normalized_rater_numbers_follow_the_source_rater_across_comments():
    def comment(identifier, source_raters):
        return {
            "id": identifier, "kind": "comment", "text": "Good.", "source": "ratings.csv#row=2",
            "annotations": [{
                "id": rater, "question_id": "emotions", "reference": "individual",
                "rater_id": rater, "values": ["joy"], "source": "ratings.csv#row=2",
            } for rater in source_raters],
        }

    export = normalize_group({
        "schema_version": 1, "dataset": "goemotions", "source_directory": "GoEmotions",
        "questions": {"emotions": {"text": "Which emotions?", "options": ["joy"], "selection": "multiple"}},
        "group": {"id": "thread", "kind": "thread", "units": [comment("first", ["1", "2"]), comment("second", ["2"])]},
    })
    first, second = export["group"]["units"]
    assert [rater["rater"] for rater in first["raters"]] == [1, 2]
    assert second["raters"][0]["rater"] == 2
    second["raters"][0]["rater"] = 1
    with pytest.raises(ValueError, match="same rater number"):
        validate_normalized_group(export)


def test_comparison_uses_one_civic_code_and_keeps_meaning_units_with_the_same_rater():
    def annotation(reference, rater, value, number=None):
        return {
            "id": f"{rater}-{number}",
            "question_id": f"content_{rater}",
            "reference": reference,
            "rater_id": rater,
            "source": "workbook.xlsx#A1",
            "values": [value],
            "details": {"meaning_unit_index_as_stored": number},
        }

    unit = {"id": "report", "annotations": [
        annotation("individual", "e", "eformal", "1"),
        annotation("individual", "e", "eleisure", "2"),
        annotation("individual", "i", "iform", "1"),
        annotation("consensus", None, "behForm"),
    ]}
    result = normalize_unit("civic-identity", unit)
    first, second = result["raters"]
    formal = [{"category": "activity", "code": "formal_participation"}]
    assert [first["rater"], second["rater"]] == [1, 2]
    assert first["decisions"][0]["codes"] == second["decisions"][0]["codes"] == result["consensus"][0]["codes"] == formal
    assert second["decisions"][0]["source"]["codes"] == ["eformal"]
    assert second["decisions"][1]["meaning_unit"] == 2
    assert second["decisions"][1]["codes"] == [{"category": "context", "code": "leisure"}]
