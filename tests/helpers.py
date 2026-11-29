"""Gemeinsame Test-Fixturen: synthetische DOCX, Vertrag, Transkript, Kodier-Arbeitsmappe."""
from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from quali_coding.extract import Transcript


def make_docx(path: Path, paragraphs: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)


def make_contract() -> dict:
    return {
        "contract_version": "contract_test",
        "schema_version": "schema_test",
        "confidence_values": ["niedrig", "mittel", "hoch"],
        "items": [
            {"id": "kompetenz", "label": "Kompetenz", "scale": "1-5"},
            {"id": "begeisterung", "label": "Begeisterung", "scale": "1-5"},
        ],
        "aspects": [
            {
                "id": "trend",
                "label": "Trend",
                "question": "Trend?",
                "value_field": "Gesamttrend mit Wortangabe",
                "allowed_values": ["Increase", "Missing"],
                "missing_values": ["Missing"],
            }
        ],
    }


def make_transcript(
    interview_id: str,
    text: str,
    *,
    tmp_path: Path,
) -> Transcript:
    return Transcript(
        interview_id=interview_id,
        path=tmp_path / f"ID_{interview_id}_extrahiert.docx",
        source_sha256=f"source-{interview_id}",
        source_text_hash=f"text-hash-{interview_id}",
        text=text,
        paragraph_count=max(text.count("\n\n") + 1, 1),
        word_count=len(text.split()),
    )


_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_P = "http://schemas.openxmlformats.org/package/2006/relationships"
_HEADER = ["interview_id", "item_id", "item_label", "aspect_id", "aspect_label", "kodierung", "belegzitat", "notizen"]


def make_human_workbook(
    path: Path,
    *,
    rows: list[list[str]] | None = None,
    metadata: dict | None = None,
    shared: bool = False,
    formula_cell: str | None = None,
) -> None:
    """Small literal OOXML fixtures, never study workbooks."""
    contract = make_contract()
    meta = {
        "reviewer": "konsens", "contract_version": contract["contract_version"],
        "schema_version": contract["schema_version"], "interviews": "105, 999",
    }
    meta.update(metadata or {})
    if rows is None:
        rows = [
            ["105", "kompetenz", "Kompetenz", "trend", "Trend", "Increase", "  B: zunächst niedrig, dann höher.\n", "Unverändert: äöü"],
            ["105", "begeisterung", "Begeisterung", "trend", "Trend", "Missing", "", ""],
            ["999", "invalid", "invalid", "invalid", "invalid", "not inspected", "", ""],
        ]
    strings: list[str] = []

    def sheet(data: list[list[str]], *, coding: bool) -> bytes:
        root = ET.Element(f"{{{_S}}}worksheet")
        body = ET.SubElement(root, f"{{{_S}}}sheetData")
        for number, values in enumerate(data, 1):
            row = ET.SubElement(body, f"{{{_S}}}row", r=str(number))
            for index, value in enumerate(values):
                address = f"{chr(65 + index)}{number}"
                cell = ET.SubElement(row, f"{{{_S}}}c", r=address)
                if shared:
                    cell.set("t", "s")
                    strings.append(value)
                    ET.SubElement(cell, f"{{{_S}}}v").text = str(len(strings) - 1)
                else:
                    cell.set("t", "inlineStr")
                    inline = ET.SubElement(cell, f"{{{_S}}}is")
                    ET.SubElement(inline, f"{{{_S}}}t").text = value
                if coding and address == formula_cell:
                    ET.SubElement(cell, f"{{{_S}}}f").text = "1+1"
        return ET.tostring(root)

    meta_xml = sheet([[key, value] for key, value in meta.items()], coding=False)
    coding_xml = sheet([_HEADER] + rows, coding=True)
    book = ET.Element(f"{{{_S}}}workbook")
    sheets = ET.SubElement(book, f"{{{_S}}}sheets")
    relations = ET.Element(f"{{{_P}}}Relationships")
    for i, name in enumerate(["Meta", "Kodierung"], 1):
        ET.SubElement(sheets, f"{{{_S}}}sheet", name=name, attrib={f"{{{_R}}}id": f"rId{i}"})
        ET.SubElement(relations, f"{{{_P}}}Relationship", Id=f"rId{i}", Target=f"/xl/worksheets/sheet{i}.xml")
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", ET.tostring(book))
        archive.writestr("xl/_rels/workbook.xml.rels", ET.tostring(relations))
        archive.writestr("xl/worksheets/sheet1.xml", meta_xml)
        archive.writestr("xl/worksheets/sheet2.xml", coding_xml)
        if shared:
            root = ET.Element(f"{{{_S}}}sst")
            for value in strings:
                item = ET.SubElement(root, f"{{{_S}}}si")
                # Rich-text runs must join without losing whitespace.
                for part in (value[:3], value[3:]):
                    run = ET.SubElement(item, f"{{{_S}}}r")
                    ET.SubElement(run, f"{{{_S}}}t").text = part
            archive.writestr("xl/sharedStrings.xml", ET.tostring(root))
