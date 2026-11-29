"""Write small, deterministic XLSX fixtures with literal cells using the standard library."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


_SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
Cell = str | int | float | None


def _column(number: int) -> str:
    name = ""
    while number:
        number, digit = divmod(number - 1, 26)
        name = chr(65 + digit) + name
    return name


def write_xlsx(path: Path, sheets: Mapping[str, Sequence[Sequence[Cell]]]) -> None:
    """Write the sheets in insertion order. None leaves a cell absent."""
    workbook = ET.Element("workbook", xmlns=_SHEET)
    sheet_list = ET.SubElement(workbook, "sheets")
    rels = ET.Element("Relationships", xmlns=_PACKAGE_REL)
    root_rels = ET.Element("Relationships", xmlns=_PACKAGE_REL)
    ET.SubElement(root_rels, "Relationship", Id="rId1", Type=_OFFICE_REL + "/officeDocument",
                  Target="xl/workbook.xml")
    types = ET.Element("Types", xmlns=_TYPES)
    ET.SubElement(types, "Default", Extension="rels",
                  ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types, "Default", Extension="xml", ContentType="application/xml")
    ET.SubElement(types, "Override", PartName="/xl/workbook.xml",
                  ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    parts = {"[Content_Types].xml": types, "_rels/.rels": root_rels, "xl/workbook.xml": workbook,
             "xl/_rels/workbook.xml.rels": rels}
    for i, (name, rows) in enumerate(sheets.items(), 1):
        member = f"worksheets/sheet{i}.xml"
        ET.SubElement(sheet_list, "sheet", {"name": name, "sheetId": str(i),
                                            f"{{{_OFFICE_REL}}}id": f"rId{i}"})
        ET.SubElement(rels, "Relationship", Id=f"rId{i}", Type=_OFFICE_REL + "/worksheet", Target=member)
        ET.SubElement(types, "Override", PartName="/xl/" + member,
                      ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        worksheet = ET.Element("worksheet", xmlns=_SHEET)
        data = ET.SubElement(worksheet, "sheetData")
        for row_number, values in enumerate(rows, 1):
            row = ET.SubElement(data, "row", r=str(row_number))
            for column_number, value in enumerate(values, 1):
                if value is None:
                    continue
                cell = ET.SubElement(row, "c", r=f"{_column(column_number)}{row_number}")
                if isinstance(value, str):
                    cell.set("t", "inlineStr")
                    text = ET.SubElement(ET.SubElement(cell, "is"), "t")
                    text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    text.text = value
                else:
                    ET.SubElement(cell, "v").text = str(value)
        parts["xl/" + member] = worksheet
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "x") as archive:
        for member, tree in parts.items():
            archive.writestr(ZipInfo(member), ET.tostring(tree, encoding="utf-8", xml_declaration=True),
                             compress_type=ZIP_DEFLATED)
