"""Render the shared study design and target-specific instructions without human ratings.

The texts and the words that lay the prompt out come from prompt_parts.toml, the order of the parts
from prompt_order.toml. A request is plain text: a system message with the instructions and the codes,
and a user message with the context and the text to be coded."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import random
import unicodedata

from study_common.coder_common import sha256_json
from . import prompt_layout
# The rule by which the repair step matches a misspelled answer name; two names must not match by it.
from .response_repair import _spelling as answer_spelling
from .study_contract import (ANSWER_FIELD, VERDICTS, Condition, Request, conditions,
                             decode_response, required_text)


_PARTS = prompt_layout.parts()
_PART, _FIELD, _LAYOUT = _PARTS["part"], _PARTS["field"], _PARTS["layout"]

# Our texts, read from prompt_parts.toml. The preregistration prints them.
ROLE = _PART["role"]["text"]
RULES = dict(_PART["general_rules"]["text"])   # keys: context, no_context (rule 1 differs)
SYSTEM_PROMPT = ROLE   # the text every system message starts with
TASKS = dict(_PART["task"]["text"])
CONTEXT_USE = _PART["context_use"]["text"]
VALUES_LEAD = _PART["values_lead"]["text"]
VALUES = dict(_PART["values"]["text"])
ANSWER_LINE = _PART["answer_line"]["text"]
QUOTE_INSTRUCTION = _PART["quote"]["text"]
REASONING_INSTRUCTION = _PART["reasoning"]["text"]
CLOSING = _PART["closing"]["text"]

# Codebook lines the prompt gives in other words, read from prompt_parts.toml. An empty text leaves the line out.
CIVIC_MODEL_RULES = {rule["codebook"]: rule["prompt"] for rule in _PARTS["rewrite"]["civic"]}
# Passages of Civic definitions the prompt corrects (an error in the original codebook); the rest stays word for word.
CIVIC_DEFINITION_CORRECTIONS = [(entry["codebook"], entry["prompt"]) for entry in _PARTS["correction"]["civic"]]
QUALI_TRENDS_ABSTENTION_WORDING = {
    rule["codebook"].casefold(): rule["prompt"] for rule in _PARTS["rewrite"]["quali-trends"]
}
QUALI_TRENDS_LEGACY_ABSTENTION_RULE = 'Für „keine Angabe“ und „Missing“ lautet die Antwort „not enough information“.'

# Code names, read from prompt_parts.toml: the heading of a code and the key of its answer.
PERSUASION_NAMES = dict(_PARTS["name"]["persuasion"])
QUALI_TRENDS_ASPECTS = tuple(_PARTS["aspect"]["quali-trends"])   # in the coding guide's order
QUALI_TRENDS_FACET_FORMS = dict(_PARTS["facet_form"]["quali-trends"])
_ASPECT_RANK = {aspect["name"]: rank for rank, aspect in enumerate(QUALI_TRENDS_ASPECTS)}


def _halves(group: list[dict]) -> tuple[list[dict], list[dict]]:
    middle = (len(group) + 1) // 2
    return group[:middle], group[middle:]


def _bundles(ordered: list[dict], level: str) -> list[list[dict]]:
    if level == "all":
        return [ordered]
    if level == "single":
        return [[question] for question in ordered]
    halves = [half for half in _halves(ordered) if half]
    if level == "halves":
        return halves
    if level == "quarters":
        return [quarter for half in halves for quarter in _halves(half) if quarter]
    raise ValueError(f"No splitting rule is implemented for the grouping level {level!r}")


def _object_schema(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _quali_trends_answer_wording(text: str) -> str:
    return QUALI_TRENDS_ABSTENTION_WORDING.get(text.strip().casefold(), text)


def _question_groups(questions: list[dict], target: dict, condition: Condition, seed: int):
    ordered = sorted(questions, key=lambda q: q["id"])
    rng = random.Random(sha256_json([seed, target["dataset"], target["cluster_id"], target["target_id"]]))
    if target["dataset"] != "quali-trends":
        rng.shuffle(ordered)
        return _bundles(ordered, condition.bundle)
    topics = {}
    for q in ordered:
        topics.setdefault(q["topic"], []).append(q)
    # Within a facet the aspects follow the coding guide; the facets are shuffled as whole blocks.
    blocks = [sorted(block, key=lambda q: _ASPECT_RANK[q["aspect"]]) for block in topics.values()]
    rng.shuffle(blocks)
    if condition.bundle == "single":
        return [[q] for block in blocks for q in block]
    return [[q for block in group for q in block] for group in _bundles(blocks, condition.bundle)]


def _upper_first(text: str) -> str:
    # Not str.capitalize(), which would lower the rest of the name.
    return text[:1].upper() + text[1:]


def _quali_trends_names(question: dict) -> dict:
    """Facet as heading, the aspect, the answer name "<facet>: <aspect>" and the definition naming the facet."""
    _, separator, facet = required_text(question, "label").partition(" · ")
    aspect_id = question["id"].rpartition("/")[2]
    aspect = next((entry for entry in QUALI_TRENDS_ASPECTS if entry["id"] == aspect_id), None)
    if not separator or facet not in QUALI_TRENDS_FACET_FORMS or aspect is None:
        raise ValueError(f"prompt_parts.toml has no facet or aspect name for the Quali-Trends code {question['id']!r}")
    # Our definition was made from the codebook's; a changed codebook must not pass unnoticed.
    if question["definition"] != aspect["codebook"]:
        raise ValueError(f"The codebook definition of {question['id']!r} is no longer the one the prompt's was made from")
    return {"heading": facet, "aspect": aspect["name"], "name": f"{facet}: {aspect['name']}",
            "definition": aspect["definition"].format(form=QUALI_TRENDS_FACET_FORMS[facet])}


def _names(question: dict, task: str) -> dict:
    """The code's name, its heading (the same except in Quali-Trends) and its Role or Aspect line."""
    code_id = question["id"]
    if task == "quali-trends":
        named = _quali_trends_names(question)
    elif task == "persuasion":
        if code_id not in PERSUASION_NAMES:
            raise ValueError(f"prompt_parts.toml has no name for the Persuasion code {code_id!r}")
        named = {"name": PERSUASION_NAMES[code_id], "role": _upper_first(required_text(question, "role"))}
    elif task == "civic":
        named = {"name": _upper_first(required_text(question, "label"))}
    else:
        named = {"name": _upper_first(code_id)}
    named.setdefault("heading", named["name"])
    # One Unicode spelling, so that the same name is always the same answer key.
    return {key: unicodedata.normalize("NFC", value) for key, value in named.items()}


def _prepared(question: dict, task: str, condition: Condition) -> dict:
    """The fields of one code that the prompt shows, with the codebook's words."""
    code = {"id": required_text(question, "id"), "definition": required_text(question, "definition")}
    for field in ("topic", "options", "option_descriptions", "rules"):
        if question.get(field):
            code[field] = question[field]
    code.update(_names(question, task))
    if task == "civic":
        for passage, corrected in CIVIC_DEFINITION_CORRECTIONS:
            code["definition"] = code["definition"].replace(passage, corrected)
    if task == "quali-trends":
        def reworded(text: str) -> str:
            return "\n".join(_quali_trends_answer_wording(line) for line in text.splitlines())
        if "option_descriptions" in code:
            code["option_descriptions"] = [reworded(line) for line in code["option_descriptions"]]
        rules = [_quali_trends_answer_wording(rule) for rule in code.pop("rules", [])
                 if rule.strip() != QUALI_TRENDS_LEGACY_ABSTENTION_RULE]
        if rules:
            code["rules"] = rules
    if condition.examples:
        if question.get("examples"):
            code["examples"] = question["examples"]
        else:
            code["examples"] = [{"text": required_text(question, "example"), "verdict": "Yes"}]
    return code


def _listed(caption: str, items: list[str]) -> str:
    return "\n".join([f"{caption}:", *(f"- {item}" for item in items)])


def _marked(name: str, body: str) -> str:
    start, end = _PART[name]["markers"]
    if f"\n{end}" in f"\n{body}":
        raise ValueError(f"The text of the part {name!r} contains its end marker")
    return f"{start}\n{body}\n{end}"


def _dataset_text(texts: dict, task: str) -> str:
    """The text for this dataset: its own, or the one for the Yes/No datasets."""
    if task in texts:
        return texts[task]
    if task in _LAYOUT["yes_no"] and "yes_no" in texts:
        return texts["yes_no"]
    raise ValueError(f"prompt_parts.toml has no text for the dataset {task!r}")


def _code_block(code: dict, condition: Condition) -> str:
    lines = []
    for name in prompt_layout.order()["code"]:
        field = _FIELD[name]
        if "factor" in field and not getattr(condition, field["factor"]):
            continue
        if name == "heading":
            lines.append(field["format"].format(code["heading"]))
        elif name == "options":
            if code.get("options"):
                if any(", " in label for label in code["options"]):
                    raise ValueError(f"An answer label of {code['id']} contains the separator ', '")
                lines.append(f"{field['caption']}: " + ", ".join(code["options"]))
                lines.extend(code.get("option_descriptions", []))
        elif name == "rules":
            if code.get("rules"):
                lines.append(_listed(field["caption"], code["rules"]))
        elif name == "example":
            for example in code.get("examples", []):
                lines.append(field["caption"].format(value=example["verdict"]) + ":\n" + example["text"])
        elif code.get(name):
            lines.append(f"{field['caption']}: {code[name]}")
    return "\n".join(lines)


def _context(context: dict) -> str:
    part = _PART["context"]
    lines = []
    for key, value in context.items():
        if key in part["alone"]:
            lines.append(required_text(context, key))
            continue
        caption = part["captions"].get(key)
        if caption is None:
            raise ValueError(f"The context field {key!r} has no caption in prompt_parts.toml")
        if value is None or value == "" or value == []:
            lines.append(f"{caption}: {_LAYOUT['empty']}")
        elif isinstance(value, str):
            lines.append(f"{caption}: {value}")
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            lines.append(_listed(caption, value))
        elif isinstance(value, list) and all(isinstance(item, dict) and set(item) == {"role", "text"}
                                             for item in value):
            lines.append("\n".join([f"{caption}:", *(f"{item['role']}: {item['text']}" for item in value)]))
        else:
            raise ValueError(f"The context field {key!r} has a shape the prompt cannot print")
    return _marked("context", "\n".join(lines))


def _compose(names: list[str], render: Callable[[str], str | None]) -> str:
    """The parts in order, separated by blank lines, with a heading where a new section starts."""
    blocks, current = [], None
    for name in names:
        text = render(name)
        if text is None:
            continue
        section = _PART[name].get("section")
        if section is not None and section != current:
            blocks.append(_LAYOUT["section"].format(section))
        current = section
        blocks.append(text)
    return "\n\n".join(blocks)


def shared_opening() -> str:
    """The start of every system message: the leading parts that have one fixed text."""
    names = []
    for name in prompt_layout.order()["system"]:
        part = _PART[name]
        if not isinstance(part.get("text"), str) or "factor" in part:
            break
        names.append(name)
    if not names:
        raise ValueError("The system message does not start with a part that is the same in every request")
    return _compose(names, lambda name: _PART[name]["text"])


def requests_for(target: dict, questions: list[dict], condition: Condition, seed: int) -> Iterator[Request]:
    """Use the same shuffled question order for every condition of one target."""
    dataset = required_text(target, "dataset")
    task = "goemotions" if dataset.casefold() == "goemotions-synthetic" else dataset
    if task not in TASKS:
        raise ValueError(f"The registered study does not support {dataset!r}")
    cluster_id = required_text(target, "cluster_id")
    target_id = required_text(target, "target_id")
    target_text = required_text(target, "text")
    codes = [_prepared(question, task, condition) for question in questions
             if not question.get("role") or question["role"] == target.get("role")]
    ids = [code["id"] for code in codes]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("The coding questions must have nonempty, unique ids")
    spellings = [answer_spelling(code["name"]) for code in codes]
    if len(set(spellings)) != len(spellings):
        raise ValueError("Two codes of this target have the same answer name, up to case and spacing")
    if task == "persuasion" and set(PERSUASION_NAMES) != {question["id"] for question in questions}:
        raise ValueError("prompt_parts.toml must name exactly the Persuasion codes of the codebook")

    fields = {}
    if condition.quote:
        fields["quote"] = {"type": "string"}
    if condition.reasoning:
        fields["reasoning"] = {"type": "string"}

    for group in _question_groups(codes, target, condition, seed):
        question_ids = tuple(code["id"] for code in group)

        def render(name: str) -> str | None:
            part = _PART[name]
            if "factor" in part and not getattr(condition, part["factor"]):
                return None
            if part.get("when") == "context" and "context" not in target:
                return None
            if name == "task_rules":
                rules = target.get("task_rules")
                if not rules:
                    return None
                if task == "civic":
                    rules = [shown for rule in rules if (shown := CIVIC_MODEL_RULES.get(rule.strip(), rule))]
                return _listed(part["caption"], rules)
            if name == "codes":
                return "\n\n".join(_code_block(code, condition) for code in group)
            if name == "context":
                return _context(target["context"]) if "context" in target else None
            if name == "speaker_role":
                return f"{part['caption']}: {target['role']}" if "role" in target else None
            if name == "target_text":
                return _marked(name, target_text)
            if "text" not in part:
                raise ValueError(f"The prompt builder has no way to fill the part {name!r}")
            text = part["text"]
            if isinstance(text, str):
                return text
            if set(text) == {"context", "no_context"}:
                return text["context" if "context" in target else "no_context"]
            return _dataset_text(text, task)

        order = prompt_layout.order()
        messages = [
            {"role": "system", "content": _compose(order["system"], render)},
            {"role": "user", "content": _compose(order["user"], render)},
        ]
        schema = _object_schema({
            code["name"]: _object_schema({**fields, ANSWER_FIELD: {
                "type": "string", "enum": [*code.get("options", VERDICTS[:2]), VERDICTS[-1]]}})
            for code in group
        })
        request_id = sha256_json([dataset, cluster_id, target_id, condition.id, messages, schema])
        yield Request(request_id, question_ids, messages, schema)
