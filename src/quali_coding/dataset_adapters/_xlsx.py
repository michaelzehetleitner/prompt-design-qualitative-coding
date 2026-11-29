"""Read selected literal XLSX cells without an external spreadsheet engine."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path
import posixpath
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from quali_coding.human import _NS, _REL_ID, _read_cell, _read_columns, _read_rows


def iter_xlsx_rows(
    path: Path,
    sheet_name: str,
    *,
    columns: Iterable[str] | None = None,
    select_by: tuple[str, str] | None = None,
) -> Iterator[tuple[int, dict[str, str]]]:
    """Yield source row numbers and literal cells, retaining row 1 for header checks.

    With a selector, unselected data rows' cells are not decoded beyond the selector.
    """
    included_columns = set(columns) if columns is not None else None
    with ZipFile(path) as archive:
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            strings = [
                "".join(node.text or "" for node in item.findall(".//s:t", _NS))
                for item in shared.findall("s:si", _NS)
            ]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = [
            sheet for sheet in workbook.findall("s:sheets/s:sheet", _NS)
            if sheet.get("name") == sheet_name
        ]
        if len(sheets) != 1:
            raise ValueError(f"Expected one worksheet {sheet_name!r} in {path}")
        relationship_id = sheets[0].get(_REL_ID)
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        matches = [relation for relation in relationships if relation.get("Id") == relationship_id]
        if len(matches) != 1 or matches[0].get("TargetMode") == "External":
            raise ValueError(f"Missing or external worksheet {sheet_name!r} in {path}")
        target = matches[0].get("Target", "")
        target = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
        if not target.startswith("xl/worksheets/"):
            raise ValueError(f"Invalid worksheet target for {sheet_name!r} in {path}")
        for row in _read_rows(archive, target):
            row_number = int(row.get("r", "0"))
            if row_number <= 0:
                raise ValueError(f"Missing source row number in {path}#{sheet_name}")
            cells = _read_columns(row)
            if select_by is not None and row_number != 1:
                selector_column, selector_value = select_by
                if _read_cell(cells.get(selector_column), strings) != selector_value:
                    continue
            yield row_number, {
                column: _read_cell(cell, strings)
                for column, cell in cells.items()
                if included_columns is None or column in included_columns
            }
