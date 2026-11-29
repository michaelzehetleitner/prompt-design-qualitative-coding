"""Recover a complete answer using only unambiguous formatting changes."""

from collections.abc import Collection
import json
import re

from .study_contract import ANSWER_FIELD, Request, answer_names, decode_response


_FENCE = re.compile(
    r"\s*(?P<fence>`{3,}|~{3,})(?:[ \t]*json)?[ \t]*\r?\n"
    r"(?P<body>.*?)\r?\n[ \t]*(?P=fence)[ \t]*\s*", re.IGNORECASE | re.DOTALL,
)
# Recognize and skip complete JSON strings, including their escape sequences. The
# comma alternative therefore applies only between JSON tokens, never to quoted text.
_STRING_OR_TRAILING_COMMA = re.compile(r'"(?:\\.|[^"\\])*"|,(?=[ \t\r\n]*[}\]])')
_TRANSFORM_ORDER = (
    "removed_json_fence", "removed_trailing_commas", "unwrapped_explicit_question_list",
    "added_single_question_wrapper", "normalized_question_ids", "normalized_field_names",
    "mapped_field_aliases", "normalized_verdicts", "stringified_integer_verdict",
)
_FIELD_ALIASES = {"answer": ANSWER_FIELD, "quotation": "quote", "rationale": "reasoning"}


def repair_before_retry(value: bool | None) -> bool:
    if value is None:
        from .collection_policy import setting
        configured = setting("Repair-Before-Retry")
        if configured not in {"TRUE", "FALSE"}:
            raise ValueError("Repair-Before-Retry must be TRUE or FALSE")
        return configured == "TRUE"
    if type(value) is not bool:
        raise ValueError("Repair-before-retry must be a Boolean")
    return value


def _without_duplicate_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key")
    return obj


def _parse_text(text: str, changes: set[str]):
    fence = _FENCE.fullmatch(text)
    if fence:
        changes.add("removed_json_fence")
        text = fence["body"]
    cleaned = _STRING_OR_TRAILING_COMMA.sub(lambda m: "" if m[0] == "," else m[0], text)
    if cleaned != text:
        changes.add("removed_trailing_commas")
    try:
        return json.loads(cleaned, object_pairs_hook=_without_duplicate_keys)
    except RecursionError as exc:
        raise ValueError("The response exceeds the JSON reader's nesting limit") from exc


def _spelling(text: str) -> str:
    return " ".join(text.split()).casefold()


def _canonical_name(raw: object, choices: Collection[str], changes: set[str], operation: str) -> str:
    if not isinstance(raw, str):
        raise ValueError("Expected a textual name or verdict")
    if raw in choices:
        return raw
    normalized = _spelling(raw)
    matches = [name for name in choices if _spelling(name) == normalized]
    if len(matches) != 1:
        raise ValueError("No unique canonical spelling")
    changes.add(operation)
    return matches[0]


def _mapped_object(raw: object, keys: Collection[str], changes: set[str], operation: str, *, fields=False) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Expected an object")
    mapped = {}
    for spelling, value in raw.items():
        alias = _FIELD_ALIASES.get(_spelling(spelling)) if fields and isinstance(spelling, str) else None
        if alias in keys and not any(_spelling(name) == _spelling(spelling) for name in keys):
            key = alias
            changes.add("mapped_field_aliases")
        else:
            key = _canonical_name(spelling, keys, changes, operation)
        if key in mapped:
            raise ValueError("Two spellings resolve to the same key")
        mapped[key] = value
    if set(mapped) != set(keys):
        raise ValueError("Incomplete object")
    return mapped


def repair_response(request: Request, raw_response: object) -> tuple[dict, list[str]] | None:
    """Return the strictly validated answer and its repairs, or None if any choice remains.

    Already valid answers have an empty repair list. The caller retains the original
    response and decides how to handle differing answers from separate attempts.
    """
    # Outside the try: a request whose schema does not match its questions is a study error, not a bad reply.
    names = answer_names(request)
    changes = set()
    try:
        raw = _parse_text(raw_response, changes) if isinstance(raw_response, str) else raw_response
        if isinstance(raw, list):
            if not all(isinstance(item, dict) and len(item) == 1 for item in raw):
                return None
            raw = _without_duplicate_keys([pair for item in raw for pair in item.items()])
            changes.add("unwrapped_explicit_question_list")
        elif (len(names) == 1 and isinstance(raw, dict) and raw
              and all(isinstance(value, str) for value in raw.values())):
            # A bare answer is possible only for a single requested question; the
            # exact required field set is still checked below.
            raw = {names[0]: raw}
            changes.add("added_single_question_wrapper")
        # The model answers under the schema's names, which need not be the internal ids.
        entries = _mapped_object(raw, names, changes, "normalized_question_ids")
        answers = {}
        for key, entry in entries.items():
            spec = request.schema["properties"][key]
            fields = _mapped_object(entry, spec["required"], changes, "normalized_field_names", fields=True)
            options = spec["properties"][ANSWER_FIELD]["enum"]
            # Some interview ratings have literal integer labels represented as JSON strings.
            if type(fields[ANSWER_FIELD]) is int and str(fields[ANSWER_FIELD]) in options:
                fields[ANSWER_FIELD] = str(fields[ANSWER_FIELD])
                changes.add("stringified_integer_verdict")
            fields[ANSWER_FIELD] = _canonical_name(fields[ANSWER_FIELD], options,
                                                   changes, "normalized_verdicts")
            answers[key] = fields
        decoded = decode_response(request, answers)
    except ValueError:
        return None
    return decoded, [name for name in _TRANSFORM_ORDER if name in changes]
