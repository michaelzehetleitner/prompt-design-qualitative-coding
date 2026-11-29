"""Read one interview's human reference answers without prompts or model calls."""
from __future__ import annotations

import posixpath
from collections.abc import Mapping
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from study_common.coder_common import sha256_bytes, sha256_json
from quali_coding.extract import Transcript

_NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_HEADERS = (
    "interview_id", "item_id", "item_label", "aspect_id", "aspect_label",
    "kodierung", "belegzitat", "notizen",
)


def _read_cell(cell: ET.Element | None, strings: list[str]) -> str:
    if cell is None:
        return ""
    if cell.find("s:f", _NS) is not None:
        raise ValueError("Human reference cells must contain literal values, not formulas")
    kind = cell.get("t", "n")
    if kind == "e":
        raise ValueError("Human reference contains an Excel error cell")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.findall("s:is//s:t", _NS))
    value = cell.find("s:v", _NS)
    text = (value.text or "") if value is not None else ""
    if kind == "s":
        try:
            index = int(text)
            if index < 0:
                raise ValueError("Negative shared-string reference")
            return strings[index]
        except (ValueError, IndexError) as exc:
            raise ValueError("Invalid XLSX shared-string reference") from exc
    return text


def _read_rows(archive: ZipFile, target: str) -> list[ET.Element]:
    root = ET.fromstring(archive.read(target))
    return root.findall("s:sheetData/s:row", _NS)


def _read_columns(row: ET.Element) -> dict[str, ET.Element]:
    columns: dict[str, ET.Element] = {}
    for cell in row.findall("s:c", _NS):
        column = "".join(c for c in cell.get("r", "") if c.isalpha())
        if not column or column in columns:
            raise ValueError("Missing or duplicate XLSX cell reference")
        columns[column] = cell
    return columns


def _normalize_legacy_rater_a_row(values: dict[str, str], items: dict, aspects: dict) -> dict[str, str]:
    """Normalize the known legacy spellings while keeping their source values."""
    original = values.copy()
    if values["aspect_id"] == "Veranstaltungs-abhängigkeit" and values["aspect_label"] == "Kontextabhängigkeit":
        values["aspect_id"] = "kontextabhaengigkeit"
    item = items.get(values["item_id"])
    if item is not None and values["item_label"] == "":
        values["item_label"] = item["label"]
    aspect = aspects.get(values["aspect_id"])
    if aspect is not None:
        canonical = {value.casefold(): value for value in aspect["allowed_values"]}
        if values["aspect_id"] == "durchschnitt" and "keine Angabe" in aspect["allowed_values"]:
            canonical["missing"] = "keine Angabe"
        answer = values["kodierung"]
        if answer not in aspect["allowed_values"]:
            values["kodierung"] = canonical.get(answer.casefold(), answer)
    return {field: raw for field, raw in original.items() if values[field] != raw}


def load_human_reference(
    workbook: Path,
    *,
    transcript: Transcript,
    contract: Mapping[str, Any],
    interview_id: str,
    allow_missing: bool = False,
    legacy_rater_a: bool = False,
    training_roster: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Select exactly one interview; leave other interviews' answer cells unread.

    Values and quotations are preserved as stored. A quoted passage is not
    reinterpreted, repaired or subjected to model-output validation rules.
    The dataset adapter may opt into the known rater_a spelling corrections.
    These retain the original values and keep the strict import default intact.
    When missing references are allowed, a metadata entry alone does not
    count as an annotation. An interview with some rows must be complete.
    """
    if transcript.interview_id != interview_id:
        raise ValueError("Selected interview ID does not match the transcript")
    data = workbook.read_bytes()
    with ZipFile(BytesIO(data)) as archive:
        strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [
                "".join(t.text or "" for t in item.findall(".//s:t", _NS))
                for item in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("s:si", _NS)
            ]
        relationships = {
            node.get("Id"): node
            for node in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        }
        sheets: dict[str, str] = {}
        book = ET.fromstring(archive.read("xl/workbook.xml"))
        for sheet in book.findall("s:sheets/s:sheet", _NS):
            name = sheet.get("name", "")
            if name not in {"Meta", "Kodierung"}:
                continue
            relation = relationships.get(sheet.get(_REL_ID))
            if relation is None or relation.get("TargetMode") == "External":
                raise ValueError(f"Missing or external worksheet: {name}")
            target = relation.get("Target", "")
            target = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
            if not target.startswith("xl/") or name in sheets:
                raise ValueError(f"Invalid or duplicate worksheet: {name}")
            sheets[name] = target
        if set(sheets) != {"Meta", "Kodierung"}:
            raise ValueError("Human workbook needs Meta and Kodierung worksheets")
        metadata: dict[str, str] = {}
        for row in _read_rows(archive, sheets["Meta"]):
            columns = _read_columns(row)
            key = _read_cell(columns.get("A"), strings).strip()
            if not key:
                continue
            if key in metadata:
                raise ValueError(f"Duplicate workbook metadata: {key}")
            metadata[key] = _read_cell(columns.get("B"), strings)
        for name in ("contract_version", "schema_version"):
            if metadata.get(name) != contract[name]:
                raise ValueError(f"Workbook {name} does not match the coding contract")
        reviewer = metadata.get("reviewer", "").strip()
        if not reviewer:
            raise ValueError("Workbook reviewer is missing")
        if legacy_rater_a and reviewer != "rater_a":
            raise ValueError("Legacy normalization requires the rater_a workbook")
        listed = None
        if "interviews" in metadata:
            listed = {value.strip() for value in metadata["interviews"].split(",")}
            if interview_id not in listed and not allow_missing:
                raise ValueError("Selected interview is absent from workbook metadata")
        rows = _read_rows(archive, sheets["Kodierung"])
        if not rows:
            raise ValueError("Kodierung worksheet is empty")
        header = _read_columns(rows[0])
        if tuple(_read_cell(header.get(chr(65 + i)), strings) for i in range(8)) != _HEADERS:
            raise ValueError("Unexpected Kodierung column headers")
        items = {item["id"]: item for item in contract["items"]}
        aspects = {aspect["id"]: aspect for aspect in contract["aspects"]}
        selected: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows[1:]:
            columns = _read_columns(row)
            if _read_cell(columns.get("A"), strings) != interview_id:
                continue
            values = {
                key: _read_cell(columns.get(chr(65 + i)), strings)
                for i, key in enumerate(_HEADERS)
            }
            legacy_fields = _normalize_legacy_rater_a_row(values, items, aspects) if legacy_rater_a else {}
            item_id, aspect_id = values["item_id"], values["aspect_id"]
            if item_id not in items or aspect_id not in aspects:
                raise ValueError("Unknown item or aspect in the selected human reference")
            key = (item_id, aspect_id)
            if key in selected:
                raise ValueError(f"Duplicate human decision: {item_id}/{aspect_id}")
            item, aspect = items[item_id], aspects[aspect_id]
            if values["item_label"] != item["label"] or values["aspect_label"] != aspect["label"]:
                raise ValueError(f"Human reference display labels do not match: {item_id}/{aspect_id}")
            value = values["kodierung"]
            if value not in aspect["allowed_values"] and not (allow_missing and value == ""):
                raise ValueError(f"Empty or invalid human answer: {item_id}/{aspect_id}")
            selected[key] = {
                "item_id": item_id,
                "item_label": item["label"],
                "item_scale": item["scale"],
                "aspect_id": aspect_id,
                "aspect_label": aspect["label"],
                "question": f"{item['label']}: {aspect['question']}",
                "answer_options": list(aspect["allowed_values"]),
                "human_answer": value,
                "supporting_quote": values["belegzitat"],
                "notes": values["notizen"],
                "source_sheet": "Kodierung",
                "source_row": int(row.get("r", "0")),
            }
            if legacy_fields:
                selected[key]["legacy_fields"] = legacy_fields
    expected = {(i, a) for i in items for a in aspects}
    # The source rater B file lists precisely the training roster in Meta, but
    # contains complete decisions on the main interviews. The dataset reader
    # supplies that independently observed roster only for main interviews.
    stale_training_roster = allow_missing and reviewer == "rater_b" and bool(training_roster) and listed == training_roster
    if selected and listed is not None and interview_id not in listed and not (legacy_rater_a or stale_training_roster):
        raise ValueError("Selected interview has rows but is absent from workbook metadata")
    if (not allow_missing or selected) and set(selected) != expected:
        raise ValueError(f"Incomplete human reference: {len(selected)} of {len(expected)} decisions")
    result = {
        "schema_id": "quali-trends-human-reference-v1",
        "dataset": "Quali-Trends",
        "interview_id": interview_id,
        "text": transcript.text,
        "text_source": {
            "path": str(transcript.path.resolve()),
            "source_sha256": transcript.source_sha256,
            "source_text_hash": transcript.source_text_hash,
        },
        "reference_source": {
            "path": str(workbook.resolve()),
            "sha256": sha256_bytes(data),
            "reviewer": reviewer,
            "contract_version": contract["contract_version"],
            "schema_version": contract["schema_version"],
            "contract_sha256": sha256_json(contract),
        },
        "questions": [selected[(i, a)] for a in aspects for i in items if (i, a) in selected],
    }
    if selected and listed is not None and interview_id not in listed:
        result["reference_source"]["interview_absent_from_metadata"] = True
    if not selected and listed is not None and interview_id in listed:
        result["reference_source"]["interview_listed_without_rows"] = True
    return result
