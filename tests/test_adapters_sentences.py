"""Synthetic XLSX fixtures for sentence-level annotation adapters."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from quali_coding.dataset_adapters import persuasion_for_good

_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _make_workbook(path: Path, rows: list[list[str]], *, formula: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet = ET.Element(f"{{{_S}}}worksheet")
    sheet_data = ET.SubElement(sheet, f"{{{_S}}}sheetData")
    for row_number, values in enumerate(rows, 1):
        row = ET.SubElement(sheet_data, f"{{{_S}}}row", r=str(row_number))
        for column, value in zip("ABCDEFGHI", values):
            cell = ET.SubElement(row, f"{{{_S}}}c", r=f"{column}{row_number}", t="inlineStr")
            text = ET.SubElement(ET.SubElement(cell, f"{{{_S}}}is"), f"{{{_S}}}t")
            text.text = value
            if cell.get("r") == formula:
                ET.SubElement(cell, f"{{{_S}}}f").text = "1+1"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{_S}" xmlns:r="{_R}"><sheets><sheet name="Sheet1" r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr("xl/worksheets/sheet1.xml", ET.tostring(sheet))


def test_persuasion_preserves_rankings_and_does_not_claim_an_unverified_codebook(tmp_path):
    _make_workbook(tmp_path / "data/AnnotatedData/300_dialog.xlsx", [
        ["", "B2", "B4", "Turn", "Unit", "er_label_1", "ee_label_1", "er_label_2", "ee_label_2"],
        ["", "42", "0", "7", "May I explain?", "greeting", "", "unmapped-secondary", ""],
        ["", "42", "1", "7", "Please do.", "", "agreement", "", "question"],
        ["", "10", "1", "0", "Text in another dialogue.", "", "unselected-label", "", ""],
    ], formula="G4")
    questions = persuasion_for_good.load_questions(tmp_path)
    assert questions["persuader-label"]["selection"] == "ranked"
    assert len(questions["persuader-label"]["options"]) == 27
    assert questions["persuadee-label"]["options"] is None
    assert "observed_options" not in questions["persuadee-label"]
    group, = persuasion_for_good.iter_groups(tmp_path, "42")
    first, second = group["units"]
    assert first["id"] != second["id"]
    assert first["details"]["turn"] == second["details"]["turn"] == "7"
    primary, = first["annotations"]
    secondary, = second["annotations"]
    assert primary["values"] == ["greeting", "unmapped-secondary"]
    assert primary["details"]["undocumented_values"] == ["unmapped-secondary"]
    assert primary["source"].endswith("#Sheet1!F2:H2")
    assert secondary["values"] == ["agreement", "question"]
    assert secondary["question_id"] == "persuadee-label"
