"""Read defaults shared with the R targets when Python is called directly."""
from datetime import date
from email.parser import Parser
from pathlib import Path
import re

from quali_coding.paths import ROOT

POLICY_FILE = ROOT / "R" / "collection_policy.dcf"
RELEASE_GATE_FIELD = "Preregistration-Published"
DATA_ORIGIN_FIELD = "Data-Origin"
# The address of the published preregistration, one space, and the day it was published.
_RELEASE_GATE = re.compile(r"(https://doi\.org/10\.[!-~]+|https://osf\.io/[!-~]+) ([1-9][0-9]{3}-[0-9]{2}-[0-9]{2})")


def setting(field: str) -> str:
    with POLICY_FILE.open(encoding="utf-8") as source:
        values = Parser().parse(source, headersonly=True).get_all(field, [])
    if len(values) != 1 or not values[0].strip():
        raise ValueError(f"Expected one collection policy value for {field}")
    return values[0].strip()


def integer_setting(field: str) -> int:
    value = setting(field)
    if not re.fullmatch(r"0|[1-9][0-9]*", value):
        raise ValueError(f"Expected a nonnegative integer for {field}: {value!r}")
    return int(value)


def _entry(field: str, policy: Path | None) -> str:
    """The field's one entry, which may be empty. The R reader applies the same rules."""
    with (policy or POLICY_FILE).open(encoding="utf-8") as source:
        entries = Parser().parse(source, headersonly=True).items()
    matches = [(name, value) for name, value in entries if name.lower() == field.lower()]
    if [name for name, _ in matches] != [field]:
        raise ValueError(f"Expected exactly one {field} entry in the collection policy")
    return matches[0][1].strip(" \t\r\n")


def release_gate(policy: Path | None = None) -> dict[str, str] | None:
    """None while the preregistration is unpublished (empty entry), else its address and publication date."""
    value = _entry(RELEASE_GATE_FIELD, policy)
    if not value:
        return None
    match = _RELEASE_GATE.fullmatch(value)
    if match is None:
        raise ValueError(f"{RELEASE_GATE_FIELD} must be empty or 'https://doi.org/10.… YYYY-MM-DD' "
                         f"or 'https://osf.io/… YYYY-MM-DD': {value!r}")
    try:
        published = date.fromisoformat(match[2])
    except ValueError:
        raise ValueError(f"{RELEASE_GATE_FIELD} has no calendar date: {match[2]!r}") from None
    if published > date.today():
        raise ValueError(f"{RELEASE_GATE_FIELD} has a date in the future: {match[2]}")
    return {"address": match[1], "date": match[2]}


def data_origin(policy: Path | None = None) -> str:
    """Invented ("synthetic") or real data. Real data require a published preregistration."""
    origin = _entry(DATA_ORIGIN_FIELD, policy)
    if origin not in ("synthetic", "real"):
        raise ValueError(f"{DATA_ORIGIN_FIELD} must be synthetic or real: {origin!r}")
    if release_gate(policy) is None and origin == "real":
        raise ValueError(f"{DATA_ORIGIN_FIELD} is real, but {RELEASE_GATE_FIELD} is empty: "
                         "real data are used only after the preregistration is published")
    return origin
