"""Read study inputs and human references without constructing model inputs."""
from collections import Counter
from collections.abc import Iterator
from importlib import import_module
from pathlib import Path

from quali_coding.dataset_adapters.comparison import normalize_group
from quali_coding.dataset_adapters.schema import OTHER_REFERENCES, SELECTION_TYPES, VERSION

_ADAPTERS = {
    "quali-trends": ("quali_trends", "Quali_Trends"),
    "civic-identity": ("civic", "Civic"),
    "persuasion-for-good": ("persuasion_for_good", "Persuasion_for_Good"),
    "goemotions": ("goemotions", "GoEmotions"),
}
DATASET_NAMES = tuple(_ADAPTERS)
_REFERENCE_TYPES = {"individual", "consensus"} | OTHER_REFERENCES


def _load_dataset(dataset: str, data_dir: Path):
    module_name, folder = _ADAPTERS[dataset]
    root = data_dir / folder
    if not root.is_dir():
        raise ValueError(f"Datensatzordner fehlt: {root}")
    adapter = import_module(f".{module_name}", __name__)
    questions = adapter.load_questions(root)
    if not questions:
        raise ValueError(f"Keine Kodierfragen für {dataset}")
    for question_id, question in questions.items():
        _check_identifier(question_id, "question")
        options = question["options"]
        if (
            not _nonempty_string(question["text"]) or question["selection"] not in SELECTION_TYPES
            or (options is not None and (
                not isinstance(options, list) or not options
                or any(not _nonempty_string(option) for option in options)
                or len(set(options)) != len(options)
            ))
        ):
            raise ValueError(f"Invalid coding question: {question_id}")
    return root, adapter, questions


def _nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_identifier(value: object, kind: str) -> None:
    if not _nonempty_string(value):
        raise ValueError(f"Missing {kind} identifier")


def _check_source(source: object, source_files: set[Path], root: Path) -> None:
    if not _nonempty_string(source):
        raise ValueError("Missing source locator")
    relative = Path(source.partition("#")[0])
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Expected source locator relative to dataset directory")
    if relative not in source_files:
        if not (root / relative).is_file():
            raise ValueError(f"Source file does not exist: {relative}")
        source_files.add(relative)


def _checked_groups(adapter, root: Path, questions: dict, group_id: str | None) -> Iterator[dict]:
    seen = set()
    source_files = set()
    for group in adapter.iter_groups(root, group_id):
        _check_identifier(group["id"], "source group")
        if group_id is not None and group["id"] != group_id:
            raise ValueError("Adapter returned a group outside the requested scope")
        if group["id"] in seen:
            raise ValueError(f"Duplicate source group: {group['id']}")
        seen.add(group["id"])
        _check_group(group, questions, source_files, root)
        yield group


def _check_group(group: dict, questions: dict, source_files: set[Path], root: Path) -> None:
    unit_ids = set()
    for unit in group["units"]:
        unit_id = unit["id"]
        _check_identifier(unit_id, "coding unit")
        _check_source(unit.get("source"), source_files, root)
        location = f"{group['id']}/{unit_id}"
        if unit_id in unit_ids:
            raise ValueError(f"Duplicate coding unit: {location}")
        unit_ids.add(unit_id)
        annotation_ids = set()
        unit_text = unit["text"]
        if unit_text is not None and not isinstance(unit_text, str):
            raise ValueError(f"Invalid source text: {location}")
        for annotation in unit["annotations"]:
            annotation_id = annotation["id"]
            _check_identifier(annotation_id, "annotation")
            _check_source(annotation.get("source"), source_files, root)
            if annotation_id in annotation_ids:
                raise ValueError(f"Duplicate human annotation: {location}/{annotation_id}")
            annotation_ids.add(annotation_id)
            _check_annotation(annotation, unit_text, questions, location, source_files, root)


def _check_annotation(
    annotation: dict, text: str | None, questions: dict, location: str, source_files: set[Path], root: Path,
) -> None:
    question = questions.get(annotation["question_id"])
    if question is None or annotation["reference"] not in _REFERENCE_TYPES:
        raise ValueError(f"Unknown coding question or reference type: {location}")
    if annotation["reference"] == "individual" and not _nonempty_string(annotation.get("rater_id")):
        raise ValueError(f"Individual annotation has no rater identifier: {location}")
    values = annotation["values"]
    if values is not None:
        if not isinstance(values, list) or any(not _nonempty_string(value) for value in values):
            raise ValueError(f"Invalid human answer representation: {location}")
        if question["selection"] == "single" and len(values) != 1:
            raise ValueError(f"Expected one category: {location}")
        if question["selection"] == "multiple" and len(set(values)) != len(values):
            raise ValueError(f"Duplicate category in multiple selection: {location}")
        options = question["options"]
        undocumented = set(annotation.get("details", {}).get("undocumented_values", ()))
        if options is not None and (set(values) - set(options)) != undocumented:
            raise ValueError(f"Unreported difference from the codebook: {location}")
    for passage in annotation.get("passages", ()):
        if not _nonempty_string(passage.get("text")):
            raise ValueError(f"Passage text missing: {location}")
        if "source" in passage:
            _check_source(passage["source"], source_files, root)
        start, end = passage.get("start"), passage.get("end")
        if "start" not in passage and "end" not in passage:
            continue
        if (
            text is None or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(text) or text[start:end] != passage["text"]
        ):
            raise ValueError(f"Passage does not match its source text: {location}")


def load_group(dataset: str, data_dir: Path, group_id: str) -> dict:
    """Return text and human reference for exactly the specified source group."""
    _check_identifier(group_id, "requested source group")
    root, adapter, questions = _load_dataset(dataset, data_dir)
    groups = list(_checked_groups(adapter, root, questions, group_id))
    if not groups:
        raise ValueError(f"Quellgruppe nicht gefunden: {group_id}")
    return _group_export(dataset, root, questions, groups[0])


def _group_export(dataset: str, root: Path, questions: dict, group: dict) -> dict:
    return {
        "schema_version": 1,
        "dataset": dataset,
        "source_directory": root.name,
        "questions": questions,
        "group": group,
    }


def inspect_dataset(dataset: str, data_dir: Path, *, normalized: bool = False) -> dict:
    """Check technical links and report counts without returning cases or answers."""
    root, adapter, questions = _load_dataset(dataset, data_dir)
    counts = dict.fromkeys((
        "groups", "groups_with_answers", "units", "units_with_text", "units_with_answers",
        "annotations", "missing_answers", "passages", "passages_with_offsets",
    ), 0)
    answers_by_reference = Counter()
    units_by_kind = Counter()
    reported_issues = Counter()
    for group in _checked_groups(adapter, root, questions, None):
        if normalized:
            normalize_group(_group_export(dataset, root, questions, group))
        counts["groups"] += 1
        group_issue = group.get("details", {}).get("issue")
        if group_issue:
            reported_issues[group_issue] += 1
        group_has_answers = False
        for unit in group["units"]:
            counts["units"] += 1
            units_by_kind[unit["kind"]] += 1
            unit_issue = unit.get("details", {}).get("issue")
            if unit_issue:
                reported_issues[unit_issue] += 1
            counts["units_with_text"] += bool(unit["text"])
            unit_has_answers = False
            for annotation in unit["annotations"]:
                counts["annotations"] += 1
                if annotation["values"] is None:
                    counts["missing_answers"] += 1
                else:
                    answers_by_reference[annotation["reference"]] += 1
                    unit_has_answers = True
                passages = annotation.get("passages", ())
                counts["passages"] += len(passages)
                counts["passages_with_offsets"] += sum("start" in passage for passage in passages)
                details = annotation.get("details", {})
                if details.get("issue"):
                    reported_issues[details["issue"]] += 1
                if details.get("undocumented_values"):
                    reported_issues["undocumented_values"] += 1
            counts["units_with_answers"] += unit_has_answers
            group_has_answers |= unit_has_answers
        counts["groups_with_answers"] += group_has_answers
    if not counts["groups"]:
        raise ValueError(f"Keine Quellgruppen für {dataset}")
    return {
        "dataset": dataset,
        **({"normalized_schema_version": VERSION} if normalized else {}),
        "coding_questions": len(questions),
        "questions_without_complete_options": [key for key, question in questions.items() if question["options"] is None],
        **counts,
        "units_by_kind": dict(units_by_kind),
        "answers_by_reference": dict(answers_by_reference),
        "reported_issues": dict(reported_issues),
    }
