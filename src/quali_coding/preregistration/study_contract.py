"""The condition grid and the request/response contract shared by rendering and scoring."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product


def response_max_retries(value: int | None) -> int:
    if value is None:
        from .collection_policy import integer_setting
        value = integer_setting("Response-Max-Retries")
    if type(value) is not int or value < 0:
        raise ValueError("Response retry count must be a nonnegative integer")
    return value


RESPONSE_FAILURE = "response_failure"
FAILED_JUDGMENT = "response failure"
# A request the provider never ran: left out of scoring and reported (preregistration, "Language Model").
PROVIDER_NOT_RUN = "provider_not_run"
NOT_RUN_JUDGMENT = "not run by the provider"

VERDICTS = ("Yes", "No", "not enough information")
# The field of one code in which the model gives the value it chose.
ANSWER_FIELD = "value"


def grouping_levels(value: Sequence[str] | None = None) -> tuple[str, ...]:
    """The study's grouping levels in registered order: as supplied by R, else read from its policy file."""
    if value is None:
        from .collection_policy import setting
        value = [level.strip() for level in setting("Grouping-Levels").split(",")]
    levels = tuple(value)
    if not levels or len(set(levels)) != len(levels) or any(type(level) is not str or not level for level in levels):
        raise ValueError("Grouping levels must be distinct, nonempty names")
    return levels


@dataclass(frozen=True)
class Condition:
    examples: bool
    reasoning: bool
    quote: bool
    bundle: str

    def __post_init__(self) -> None:
        if type(self.bundle) is not str or not self.bundle:
            raise ValueError("The grouping level must be a nonempty name")
        if any(type(switch) is not bool for switch in (self.examples, self.reasoning, self.quote)):
            raise ValueError("The examples, reasoning and quote switches must be boolean")

    @property
    def id(self) -> str:
        return (
            f"examples-{int(self.examples)}_reasoning-{int(self.reasoning)}"
            f"_quote-{int(self.quote)}_{self.bundle}"
        )


def conditions(levels: Sequence[str] | None = None) -> tuple[Condition, ...]:
    switches = (False, True)
    return tuple(
        Condition(*settings)
        for settings in product(switches, switches, switches, grouping_levels(levels))
    )


@dataclass(frozen=True)
class Request:
    id: str
    question_ids: tuple[str, ...]
    messages: list[dict]
    schema: dict


def required_text(record: dict, field: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or empty text for {field!r}")
    return value


def answer_names(request: Request) -> tuple[str, ...]:
    """The names the model answers under: the schema's keys, one per question id and in the same order."""
    names = tuple(request.schema["required"])
    if names != tuple(request.schema["properties"]) or len(names) != len(request.question_ids):
        raise ValueError("The schema must name one answer per requested question, in order")
    return names


def answer_ids(request: Request) -> dict[str, str]:
    """Each answer name with the internal question id it stands for; scoring works on the ids."""
    return dict(zip(answer_names(request), request.question_ids))


def decode_response(request: Request, response: dict) -> dict[str, dict[str, str]]:
    """Reject incomplete or malformed structured responses; retain verbatim field values.

    The result is keyed by the answer names the model used, as the stored answers are.
    """
    names = answer_names(request)
    if not isinstance(response, dict) or set(response) != set(names):
        raise ValueError("The response must contain exactly the requested answer names")
    decoded = {}
    for key in names:
        required = request.schema["properties"][key]["required"]
        entry = response[key]
        if not isinstance(entry, dict) or set(entry) != set(required):
            raise ValueError(f"Question {key!r} must have exactly these fields: {required}")
        if entry[ANSWER_FIELD] not in request.schema["properties"][key]["properties"][ANSWER_FIELD]["enum"]:
            raise ValueError(f"Question {key!r} has an unknown value")
        decoded[key] = {field: required_text(entry, field) for field in required}
    return decoded
