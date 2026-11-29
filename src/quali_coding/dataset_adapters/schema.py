"""Runtime checks for the normalized dataset export."""

import json


VERSION = 2
SELECTION_TYPES = {"single", "multiple", "ranked"}
OTHER_REFERENCES = {"aggregate", "final"}


def _require(condition: bool, location: str, expected: str) -> None:
    if not condition:
        raise ValueError(f"Invalid normalized export at {location}: expected {expected}")


def _fields(value: object, location: str, required: str, optional: str = "") -> None:
    _require(isinstance(value, dict), location, "an object")
    missing = set(required.split()) - value.keys()
    extra = value.keys() - set((required + " " + optional).split())
    _require(not missing, location, f"fields {', '.join(sorted(missing))}")
    _require(not extra, location, f"no extra fields ({', '.join(sorted(map(str, extra)))})")
    if "details" in value:
        _require(isinstance(value["details"], dict), f"{location}.details", "an object")
        try:
            json.dumps(value["details"], allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid JSON details at {location}: {exc}") from exc


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _strings(value: dict, location: str, fields: str) -> None:
    for key in fields.split():
        _require(_nonempty(value[key]), f"{location}.{key}", "a non-empty string")


def _codes(value: object, location: str) -> None:
    if value is None:
        return
    _require(isinstance(value, list), location, "a list or null")
    for code in value:
        _fields(code, location, "category code")
        _strings(code, location, "code")
        _require(code["category"] is None or _nonempty(code["category"]),
                 f"{location}.category", "a non-empty string or null")


def _check_decisions(
    decisions: object, location: str, tasks: dict, text: str | None, reference: str,
) -> list[str]:
    _require(isinstance(decisions, list), location, "a list of decisions")
    raters = []
    for index, decision in enumerate(decisions):
        path = f"{location}[{index}]"
        fields = "task codes source"
        if reference == "other_references":
            fields += " reference"
        _fields(decision, path, fields, "details meaning_unit passages")
        _strings(decision, path, "task")
        task = tasks.get(decision["task"])
        _require(task is not None, f"{path}.task", "a task declared in this export")
        if reference == "other_references":
            _strings(decision, path, "reference")
            _require(decision["reference"] in OTHER_REFERENCES, f"{path}.reference", "aggregate or final")
        codes = decision["codes"]
        _codes(codes, f"{path}.codes")
        if codes is not None and task["selection"] == "single":
            _require(len(codes) == 1, f"{path}.codes", "exactly one code for single selection")
        if "meaning_unit" in decision:
            number = decision["meaning_unit"]
            _require(type(number) is int and number >= 0, f"{path}.meaning_unit", "a nonnegative integer")
        source = decision["source"]
        _fields(source, f"{path}.source", "location annotation_id question_id codes", "rater_id")
        _strings(source, f"{path}.source", "location annotation_id question_id")
        raw_codes = source["codes"]
        _require(raw_codes is None or (isinstance(raw_codes, list) and all(map(_nonempty, raw_codes))),
                 f"{path}.source.codes", "a list of source labels or null")
        if reference == "individual" or "rater_id" in source:
            _require(_nonempty(source.get("rater_id")), f"{path}.source.rater_id", "a source rater ID")
            if reference == "individual":
                raters.append(source["rater_id"])
        passages = decision.get("passages", [])
        _require(isinstance(passages, list), f"{path}.passages", "a list")
        for passage in passages:
            passage_path = f"{path}.passages"
            _fields(passage, passage_path, "text", "source details start end")
            _strings(passage, passage_path, "text")
            if "source" in passage:
                _strings(passage, passage_path, "source")
            if "start" in passage or "end" in passage:
                start, end = passage.get("start"), passage.get("end")
                _require(text is not None and type(start) is int and type(end) is int
                         and 0 <= start < end <= len(text) and text[start:end] == passage["text"],
                         passage_path, "paired offsets that reproduce the passage")
    return raters


def validate_normalized_group(export: dict) -> None:
    """Reject invalid version-2 exports without coercing values."""
    _fields(export, "export", "schema_version dataset source_directory tasks group")
    _require(type(export["schema_version"]) is int and export["schema_version"] == VERSION,
             "schema_version", str(VERSION))
    _strings(export, "export", "dataset source_directory")
    tasks = export["tasks"]
    _require(isinstance(tasks, dict) and bool(tasks), "tasks", "a non-empty object")
    for key, task in tasks.items():
        _require(_nonempty(key), "tasks", "a non-empty task ID")
        path = f"tasks.{key}"
        _fields(task, path, "text options selection", "source details")
        _strings(task, path, "text selection")
        if "source" in task:
            _strings(task, path, "source")
        _require(task["selection"] in SELECTION_TYPES, f"{path}.selection", "single, multiple or ranked")
        _codes(task["options"], f"{path}.options")

    group = export["group"]
    _fields(group, "group", "id kind units", "details")
    _strings(group, "group", "id kind")
    _require(isinstance(group["units"], list), "group.units", "a list")
    unit_ids = set()
    rater_ids = {}
    rater_numbers = {}
    for index, unit in enumerate(group["units"]):
        path = f"group[{group['id']}].units[{index}]"
        _fields(unit, path, "id kind text source raters consensus other_references", "details")
        _strings(unit, path, "id kind source")
        _require(unit["id"] not in unit_ids, f"{path}.id", "a unique unit ID")
        unit_ids.add(unit["id"])
        text = unit["text"]
        _require(text is None or isinstance(text, str), f"{path}.text", "a string or null")
        _require(isinstance(unit["raters"], list), f"{path}.raters", "a list")
        numbers = set()
        for rater in unit["raters"]:
            rater_path = f"{path}.raters"
            _fields(rater, rater_path, "rater decisions")
            number = rater["rater"]
            _require(type(number) is int and number > 0 and number not in numbers,
                     rater_path, "a unique positive integer rater number")
            numbers.add(number)
            source_ids = set(_check_decisions(rater["decisions"], rater_path, tasks, text, "individual"))
            _require(len(source_ids) == 1, rater_path, "decisions by one source rater")
            source_id = source_ids.pop()
            _require(rater_ids.setdefault(number, source_id) == source_id
                     and rater_numbers.setdefault(source_id, number) == number,
                     rater_path, "the same rater number for each source ID within the group")
        if unit["consensus"] is not None:
            _check_decisions(unit["consensus"], f"{path}.consensus", tasks, text, "consensus")
        _check_decisions(unit["other_references"], f"{path}.other_references", tasks, text, "other_references")
