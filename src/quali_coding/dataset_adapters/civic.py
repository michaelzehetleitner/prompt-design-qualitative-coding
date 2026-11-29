"""Read Civic Identity consensus and individual reliability annotations."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from string import ascii_uppercase

from quali_coding.dataset_adapters._xlsx import iter_xlsx_rows


_CONSENSUS = "gold/Konsens.xlsx"
_CONSENSUS_SHEET = "Tabelle3"
_RELIABILITY = "gold/Reliability.xlsx"
_RELIABILITY_SHEET = "Tabelle1"
_COLUMNS = tuple(ascii_uppercase) + tuple(a + b for a in "ABC" for b in ascii_uppercase)


def _columns(first: str, last: str) -> tuple[str, ...]:
    return _COLUMNS[_COLUMNS.index(first):_COLUMNS.index(last) + 1]


_CONSENSUS_CODES = _columns("O", "AZ")
_RELIABILITY_LAYOUTS = (
    ("e", "A", "B", "C", "D", _columns("E", "AR"), "AH", "AQ"),
    ("i", "AS", "AT", "AU", "AV", _columns("AX", "CK"), "CA", "CJ"),
)


def _header_codes(header: dict[str, str], columns: tuple[str, ...]) -> list[str]:
    codes = [header.get(column, "") for column in columns]
    if "" in codes or len(codes) != len(set(codes)):
        raise ValueError("Missing or duplicate Civic Identity code columns")
    return codes


def load_questions(root: Path) -> dict[str, dict]:
    _, header = next(iter_xlsx_rows(root / _CONSENSUS, _CONSENSUS_SHEET, columns=_CONSENSUS_CODES))
    consensus = _header_codes(header, _CONSENSUS_CODES)
    questions = {
        "consensus_content": {
            "text": "Which content codes are recorded for this daily narrative?",
            "options": consensus,
            "selection": "multiple",
            "source": f"{_CONSENSUS}#{_CONSENSUS_SHEET}!O1:AZ1",
            "details": {
                "options_scope": "consensus workbook columns",
                "codebook": "Kodierleitfaden.docx#Table S3",
                "additional_export_code": "notfelt",
            },
        },
    }
    reliability_codes = tuple(column for layout in _RELIABILITY_LAYOUTS for column in layout[5])
    _, header = next(iter_xlsx_rows(root / _RELIABILITY, _RELIABILITY_SHEET, columns=reliability_codes))
    for rater, _, _, _, _, columns, no_answer, open_code in _RELIABILITY_LAYOUTS:
        coded = tuple(column for column in columns if column not in {no_answer, open_code})
        questions[f"individual_content_{rater}"] = {
            "text": "Which content codes are recorded by this rater?",
            "options": _header_codes(header, coded),
            "selection": "multiple",
            "source": f"{_RELIABILITY}#{_RELIABILITY_SHEET}!{columns[0]}1:{columns[-1]}1",
            "details": {
                "options_scope": "rater workbook columns, without no-answer and open-code fields",
                "codebook": "Kodierleitfaden.docx#Table S3",
            },
        }
    return questions


def _read_codes(row: dict[str, str], codes: dict[str, str]) -> tuple[list[str] | None, dict]:
    values = [code for column, code in codes.items() if row.get(column) == "1"]
    blank = [code for column, code in codes.items() if not row.get(column)]
    unexpected = {
        code: row[column] for column, code in codes.items() if row.get(column) not in {None, "", "0", "1"}
    }
    details = {}
    if blank:
        details["blank_indicators"] = blank
    if unexpected:
        details["unexpected_indicator_values"] = unexpected
        details["issue"] = "unexpected_indicator_values"
    if len(blank) + len(unexpected) == len(codes):
        return None, details
    return values, details


def _narrative(text: str) -> str | None:
    return None if text.strip() in {"", "."} else text


def iter_groups(root: Path, group_id: str | None = None) -> Iterator[dict]:
    people: dict[str, list[dict]] = defaultdict(list)
    report_links: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    consensus_rows = iter_xlsx_rows(
        root / _CONSENSUS, _CONSENSUS_SHEET,
        columns=("A", "B", "J", "K", "L", "M", *_CONSENSUS_CODES),
        select_by=("A", group_id) if group_id is not None else None,
    )
    _, header = next(consensus_rows)
    if [header.get(column) for column in ("A", "B", "J", "K", "L", "M")] != [
        "ID", "dciv", "promptDate", "promptTime", "recDate", "recTime",
    ]:
        raise ValueError("Unexpected Civic Identity consensus source columns")
    codes = dict(zip(_CONSENSUS_CODES, _header_codes(header, _CONSENSUS_CODES)))
    for row_number, row in consensus_rows:
        person_id = row.get("A", "")
        if not person_id:
            continue
        raw_text = row.get("B", "")
        narrative = _narrative(raw_text)
        values, answer_details = _read_codes(row, codes)
        if narrative is None and not values:
            values = None
        details = {
            "prompt_date_as_stored": row.get("J", ""),
            "prompt_time_as_stored": row.get("K", ""),
            "recording_date_as_stored": row.get("L", ""),
            "recording_time_as_stored": row.get("M", ""),
        }
        if narrative is None:
            details["missing_text_marker"] = raw_text
        report = {
            "id": f"report:{row_number}",
            "kind": "daily_narrative",
            "text": narrative,
            "source": f"{_CONSENSUS}#{_CONSENSUS_SHEET}!B{row_number}",
            "annotations": [{
                "id": "consensus",
                "question_id": "consensus_content",
                "values": values,
                "reference": "consensus",
                "source": f"{_CONSENSUS}#{_CONSENSUS_SHEET}!O{row_number}:AZ{row_number}",
                "details": answer_details,
            }],
            "details": details,
        }
        people[person_id].append(report)
        for date in {row.get("J", ""), row.get("L", "")} - {""}:
            if narrative is not None:
                report_links[(person_id, date, raw_text)].append(report)

    for rater, person, date, meaning_unit, text, columns, no_answer, open_code in _RELIABILITY_LAYOUTS:
        rows = iter_xlsx_rows(
            root / _RELIABILITY, _RELIABILITY_SHEET,
            columns=(person, date, meaning_unit, text, *columns),
            select_by=(person, group_id) if group_id is not None else None,
        )
        _, header = next(rows)
        selected_columns = tuple(column for column in columns if column not in {no_answer, open_code})
        codes = dict(zip(selected_columns, _header_codes(header, selected_columns)))
        if [header.get(column) for column in (person, date, meaning_unit, text, no_answer, open_code)] != [
            f"{rater}{suffix}" for suffix in ("id", "dat", "row", "con", "na", "offenes")
        ]:
            raise ValueError(f"Unexpected Civic Identity reliability columns for source rater {rater}")
        for row_number, row in rows:
            person_id = row.get(person, "")
            if not person_id:
                continue
            raw_text = row.get(text, "")
            date_value = row.get(date, "")
            links = report_links.get((person_id, date_value, raw_text), [])
            values, details = _read_codes(row, codes)
            no_answer_value = row.get(no_answer, "")
            if no_answer_value == "1" and not values:
                values = None
            details.update({
                "meaning_unit_index_as_stored": row.get(meaning_unit) or None,
                "no_answer_indicator_as_stored": no_answer_value,
                "open_code_as_stored": row.get(open_code, ""),
            })
            annotation = {
                "id": f"{rater}:{row_number}",
                "question_id": f"individual_content_{rater}",
                "values": values,
                "reference": "individual",
                "rater_id": rater,
                "source": f"{_RELIABILITY}#{_RELIABILITY_SHEET}!{columns[0]}{row_number}:{columns[-1]}{row_number}",
                "details": details,
            }
            if len(links) == 1:
                links[0]["annotations"].append(annotation)
            else:
                details.setdefault("issue", "ambiguous_consensus_link" if links else "unmatched_consensus_link")
                people[person_id].append({
                    "id": f"reliability:{rater}:{row_number}",
                    "kind": "reliability_narrative",
                    "text": _narrative(raw_text),
                    "source": f"{_RELIABILITY}#{_RELIABILITY_SHEET}!{text}{row_number}",
                    "annotations": [annotation],
                    "details": {
                        "consensus_link": "ambiguous" if links else "unmatched",
                        "date_as_stored": date_value,
                    },
                })
    for person_id, units in people.items():
        yield {"id": person_id, "kind": "person", "units": units}
