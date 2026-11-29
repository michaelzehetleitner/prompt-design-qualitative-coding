from csv import DictWriter
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZipFile

from quali_coding.dataset_adapters import civic, goemotions


def _write_csv(path: Path, headers: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def test_goemotions_keeps_threads_raters_and_unclear_abstentions(tmp_path):
    labels = tmp_path / "goemotions/data/emotions.txt"
    labels.parent.mkdir(parents=True)
    labels.write_text("joy\nsadness\nneutral\n", encoding="utf-8")
    headers = ["text", "id", "link_id", "parent_id", "rater_id", "example_very_unclear", "joy", "sadness", "neutral"]
    comment = {"text": "This is made up.", "id": "c1", "link_id": "t1", "parent_id": "t1"}
    rows = [
        [{**comment, "rater_id": "1", "example_very_unclear": "False", "joy": 1, "sadness": 1, "neutral": 0}],
        [{**comment, "rater_id": "2", "example_very_unclear": "True", "joy": 0, "sadness": 0, "neutral": 0}],
        [{**comment, "id": "c2", "link_id": "t2", "rater_id": "1", "example_very_unclear": "True",
          "joy": 0, "sadness": 0, "neutral": 1}],
    ]
    for i, records in enumerate(rows, 1):
        _write_csv(tmp_path / f"goemotions/data/full_dataset/goemotions_{i}.csv", headers, records)
    assert goemotions.load_questions(tmp_path)["emotions"]["options"] == ["joy", "sadness", "neutral"]
    group, = goemotions.iter_groups(tmp_path, "t1")
    assert (group["id"], group["kind"]) == ("t1", "thread")
    unit, = group["units"]
    assert unit["id"] == "c1"
    assert [(a["rater_id"], a["question_id"], a["values"]) for a in unit["annotations"]] == [
        ("1", "emotions", ["joy", "sadness"]),
        ("1", "very_unclear", ["False"]),
        ("2", "emotions", None),
        ("2", "very_unclear", ["True"]),
    ]
    assert unit["annotations"][2]["details"] == {"status": "unclear_abstention", "stored_values": []}
    assert unit["annotations"][-1]["source"].endswith("goemotions_2.csv#row=2")
    other_group, = goemotions.iter_groups(tmp_path, "t2")
    assert [a["values"] for a in other_group["units"][0]["annotations"]] == [["neutral"], ["True"]]


def _write_xlsx(path: Path, sheet: str, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row_xml = []
    for number, row in enumerate(rows, 1):
        cells = "".join(
            f'<c r="{column}{number}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for column, value in row.items()
        )
        row_xml.append(f'<row r="{number}">{cells}</row>')
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
                         f'<sheet name={quoteattr(sheet)} sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels",
                         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr("xl/worksheets/sheet1.xml",
                         f'<worksheet xmlns="{ns}"><sheetData>{"".join(row_xml)}</sheetData></worksheet>')


def test_civic_separates_consensus_and_source_raters_without_guessing_links(tmp_path):
    codes = {column: f"code{column}" for column in civic._CONSENSUS_CODES}
    codes.update({"AH": "behDis", "AR": "notfelt"})
    zeros = dict.fromkeys(codes, "0")
    _write_xlsx(tmp_path / "gold/Konsens.xlsx", "Tabelle3", [
        {"A": "ID", "B": "dciv", "J": "promptDate", "K": "promptTime", "L": "recDate", "M": "recTime", **codes},
        {"A": "10", "B": "Example report", "J": "45200", "K": "0.4", "L": "45200", "M": "0.5",
         **zeros, "O": "1", "AH": "2"},
        {"A": "10", "B": ".", "J": "45201", "L": "45201", **zeros},
    ])
    reliability_header = {}
    rating = {}
    for rater, person, date, meaning_unit, text, columns, no_answer, open_code in civic._RELIABILITY_LAYOUTS:
        reliability_header.update({column: f"{rater}{column}" for column in columns})
        reliability_header.update({person: f"{rater}id", date: f"{rater}dat", meaning_unit: f"{rater}row",
                                   text: f"{rater}con", no_answer: f"{rater}na", open_code: f"{rater}offenes"})
        rating.update(dict.fromkeys(columns, "0"))
        rating.update({person: "10", date: "45200", meaning_unit: "2", text: "Example report"})
    rating.update({"E": "1", "CA": "1", "CJ": "Open-code example"})
    _write_xlsx(tmp_path / "gold/Reliability.xlsx", "Tabelle1", [
        reliability_header, rating, {**rating, "D": "Unmatched source text", "AS": "99"},
    ])
    questions = civic.load_questions(tmp_path)
    assert len(questions["consensus_content"]["options"]) == 38
    assert questions["consensus_content"]["details"]["additional_export_code"] == "notfelt"
    assert "ina" not in questions["individual_content_i"]["options"]
    person, = civic.iter_groups(tmp_path, "10")
    report, missing, unmatched = person["units"]
    consensus, rater_e, rater_i = report["annotations"]
    assert consensus["values"] == ["codeO"]
    assert consensus["details"]["unexpected_indicator_values"] == {"behDis": "2"}
    assert rater_e["values"] == ["eE"]
    assert rater_e["details"]["meaning_unit_index_as_stored"] == "2"
    assert rater_i["values"] is None
    assert rater_i["details"]["open_code_as_stored"] == "Open-code example"
    assert missing["text"] is None and missing["annotations"][0]["values"] is None
    assert missing["details"]["missing_text_marker"] == "."
    assert unmatched["details"]["consensus_link"] == "unmatched"
    assert unmatched["source"].endswith("Tabelle1!D3")
