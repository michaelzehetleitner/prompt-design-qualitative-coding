"""Read ordered role-specific sentence labels from Persuasion for Good."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from quali_coding.dataset_adapters._xlsx import iter_xlsx_rows

_FILE = Path("data/AnnotatedData/300_dialog.xlsx")
_SHEET = "Sheet1"
_HEADERS = {
    "B": "B2", "C": "B4", "D": "Turn", "E": "Unit",
    "F": "er_label_1", "G": "ee_label_1", "H": "er_label_2", "I": "ee_label_2",
}

# Persuader scheme headings in the annotation workbook's spelling. The scheme's
# `self-modelling` corresponds to `self-modeling` in the workbook.
_PERSUADER_OPTIONS = (
    "logical-appeal", "emotion-appeal", "credibility-appeal", "foot-in-the-door", "self-modeling",
    "personal-story", "donation-information", "source-related-inquiry", "task-related-inquiry",
    "personal-related-inquiry", "proposition-of-donation", "ask-donation-amount", "confirm-donation",
    "ask-donate-more", "positive-to-inquiry", "negative-to-inquiry", "neutral-to-inquiry",
    "comment-partner", "thank", "you-are-welcome", "ask-not-donate-reason", "greeting", "closing",
    "acknowledgement", "praise-user", "off-task", "other",
)


def _read_data_rows(
    root: Path, columns: str, group_id: str | None = None,
) -> Iterator[tuple[int, dict[str, str]]]:
    select_by = ("B", group_id) if group_id is not None else None
    rows = iter_xlsx_rows(root / _FILE, _SHEET, columns=columns, select_by=select_by)
    if next(rows, None) != (1, {column: _HEADERS[column] for column in columns}):
        raise ValueError(f"Unexpected Persuasion for Good worksheet headers in {_FILE}")
    yield from rows


def load_questions(root: Path) -> dict[str, dict]:
    return {
        "persuader-label": {
            "text": "What is the primary and, when present, secondary label for the persuader's sentence?",
            "options": list(_PERSUADER_OPTIONS),
            "selection": "ranked",
        },
        "persuadee-label": {
            "text": "What is the primary and, when present, secondary label for the persuadee's sentence?",
            # The codebook does not specify the complete set of options for this role.
            "options": None,
            "selection": "ranked",
        },
    }


def iter_groups(root: Path, group_id: str | None = None) -> Iterator[dict]:
    groups: dict[str, list[dict]] = {}
    location = f"{_FILE.as_posix()}#{_SHEET}!"
    for row_number, cells in _read_data_rows(root, "BCDEFGHI", group_id):
        dialogue = cells.get("B", "")
        role_code = cells.get("C", "")
        if not dialogue.strip() or role_code not in {"0", "1"}:
            raise ValueError(f"Missing dialogue ID or unknown role at {location}B{row_number}:C{row_number}")
        role, primary_col, secondary_col = ("persuader", "F", "H") if role_code == "0" else ("persuadee", "G", "I")
        question_id = f"{role}-label"
        primary = cells.get(primary_col, "")
        secondary = cells.get(secondary_col, "")
        values = [value.strip() for value in (primary, secondary) if value.strip()] if primary.strip() else None
        details = {
            "raw_primary_label": primary,
            "raw_secondary_label": secondary,
            "primary_cell": f"{primary_col}{row_number}",
            "secondary_cell": f"{secondary_col}{row_number}",
        }
        if role == "persuader" and values is not None:
            undocumented = [value for value in values if value not in _PERSUADER_OPTIONS]
            if undocumented:
                details["undocumented_values"] = undocumented
        if not primary.strip() and secondary.strip():
            details["secondary_without_primary"] = True
        text = cells.get("E", "")
        groups.setdefault(dialogue, []).append({
            "id": f"row:{row_number}",
            "kind": "sentence",
            "text": text if text.strip() else None,
            "source": f"{location}E{row_number}",
            "details": {"role": role, "role_code": role_code, "turn": cells.get("D", "")},
            "annotations": [{
                "id": question_id,
                "question_id": question_id,
                "values": values,
                "reference": "final",
                "source": f"{location}{primary_col}{row_number}:{secondary_col}{row_number}",
                "details": details,
            }],
        })
    for dialogue, units in sorted(groups.items()):
        yield {"id": dialogue, "kind": "dialogue", "units": units}
