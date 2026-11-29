"""The parts of one request: texts and layout words from prompt_parts.toml, their order from prompt_order.toml."""

from __future__ import annotations

from functools import cache
from pathlib import Path
import tomllib

PARTS_FILE = Path(__file__).with_name("prompt_parts.toml")
ORDER_FILE = Path(__file__).with_name("prompt_order.toml")
_KINDS = {"same", "exp", "text"}
_FACTORS = {"quote", "reasoning", "examples"}
_WHEN = {"context"}


@cache
def parts() -> dict:
    """The parts file, checked. Callers must not change the returned dictionaries."""
    data = tomllib.loads(PARTS_FILE.read_text(encoding="utf-8"))
    for group in ("part", "field"):
        for name, entry in data[group].items():
            if entry.get("kind") not in _KINDS or not entry.get("placeholder"):
                raise ValueError(f"{group} {name!r} needs a placeholder and a kind out of {sorted(_KINDS)}")
            if "factor" in entry and entry["factor"] not in _FACTORS:
                raise ValueError(f"{group} {name!r} names an unknown factor {entry['factor']!r}")
            if "when" in entry and entry["when"] not in _WHEN:
                raise ValueError(f"{group} {name!r} names an unknown condition {entry['when']!r}")
    _check_names(data)
    return data


def _texts(table: object) -> bool:
    return (isinstance(table, dict) and bool(table)
            and all(isinstance(value, str) and value.strip() for value in table.values()))


def _check_names(data: dict) -> None:
    """The code-name tables: a name per Persuasion id, and per Quali-Trends aspect its name and definitions."""
    if not _texts(data.get("name", {}).get("persuasion")):
        raise ValueError("name.persuasion must give a nonempty name per internal id")
    if not _texts(data.get("facet_form", {}).get("quali-trends")):
        raise ValueError("facet_form.quali-trends must give a nonempty form per facet")
    corrections = data.get("correction", {}).get("civic")
    if (not isinstance(corrections, list) or not corrections
            or any(not isinstance(c, dict) or set(c) != {"codebook", "prompt"} or not _texts(c) for c in corrections)):
        raise ValueError("Each correction.civic entry needs exactly the texts codebook and prompt")
    aspects = data.get("aspect", {}).get("quali-trends")
    keys = {"id", "name", "codebook", "definition"}
    if (not isinstance(aspects, list) or not aspects
            or any(not isinstance(a, dict) or set(a) != keys or not _texts(a) for a in aspects)):
        raise ValueError(f"Each aspect.quali-trends entry needs exactly these texts: {sorted(keys)}")
    for key in ("id", "name"):
        if len({a[key] for a in aspects}) != len(aspects):
            raise ValueError(f"The Quali-Trends aspects must have distinct values for {key!r}")
    if any(a["definition"].count("{form}") != 1 or a["definition"].count("{") != 1 for a in aspects):
        raise ValueError("Each Quali-Trends definition names the facet exactly once, as {form}")


@cache
def order() -> dict:
    """The order file, checked against the parts file: every part and every field once."""
    data = tomllib.loads(ORDER_FILE.read_text(encoding="utf-8"))
    if set(data) != {"system", "user", "code"}:
        raise ValueError("prompt_order.toml lists system, user and code, and nothing else")
    listed = [*data["system"], *data["user"]]
    if len(listed) != len(set(listed)) or set(listed) != set(parts()["part"]):
        raise ValueError("prompt_order.toml must list every part of prompt_parts.toml exactly once")
    if len(data["code"]) != len(set(data["code"])) or set(data["code"]) != set(parts()["field"]):
        raise ValueError("prompt_order.toml must list every field of prompt_parts.toml exactly once")
    return data


def marked(content: str, name: str) -> str:
    """The text between the start and end markers of a part, as a request shows it."""
    start, end = parts()["part"][name]["markers"]
    _, found, rest = content.partition(f"{start}\n")
    body, closed, _ = rest.partition(f"\n{end}")
    if not found or not closed:
        raise ValueError(f"The message has no part {name!r} between its markers")
    return body


def example_caption_start() -> str:
    """The words every printed example starts with."""
    return parts()["field"]["example"]["caption"].split("{", 1)[0]


def figure() -> dict:
    """What the figure "Parts of one request" draws: per message its sections, per section its rows."""
    entries, sequence = parts(), order()

    def row(entry: dict) -> dict:
        return {"placeholder": f"<{entry['placeholder']}>", "note": entry.get("note", ""), "kind": entry["kind"]}

    messages = []
    for message in ("system", "user"):
        sections = []
        for name in sequence[message]:
            part = entries["part"][name]
            heading = part.get("section", "")
            if not sections or sections[-1]["heading"] != heading:
                sections.append({"heading": heading, "rows": []})
            item = row(part)
            if name == "codes":
                item["fields"] = [row(entries["field"][field]) for field in sequence["code"]]
            sections[-1]["rows"].append(item)
        messages.append({"message": message, "sections": sections})
    return {"messages": messages}
