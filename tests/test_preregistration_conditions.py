from dataclasses import replace

import pytest

from quali_coding.preregistration import conditions as conditions_module, prompt_layout
from quali_coding.preregistration.conditions import (
    ANSWER_LINE, CLOSING, CONTEXT_USE, QUOTE_INSTRUCTION, REASONING_INSTRUCTION, RULES, SYSTEM_PROMPT, TASKS,
    VALUES, VALUES_LEAD, VERDICTS, Condition, conditions, decode_response, requests_for, shared_opening,
    PERSUASION_NAMES, QUALI_TRENDS_ASPECTS, QUALI_TRENDS_FACET_FORMS,
)
from quali_coding.preregistration.study_contract import grouping_levels


TARGET = {
    "dataset": "goemotions", "cluster_id": "thread-1", "target_id": "comment-1",
    "text": "I am so pleased for them!", "references": {"emotion-0": "hidden reference marker"},
}
QUESTIONS = [
    {"id": f"emotion-{i}", "definition": f"Definition {i}", "example": f"Positive example {i}",
     "internal_note": "hidden annotation note"}
    for i in range(27)
]
BASE = Condition(examples=False, reasoning=False, quote=False, bundle="all")


def test_all_crossings_have_the_same_order_and_nested_groups():
    listed = conditions()
    assert len({condition.id for condition in listed}) == len(listed) == 32
    order = next(requests_for(TARGET, QUESTIONS, BASE, seed=18)).question_ids
    grouped = {}
    for condition in listed:
        bundles = [request.question_ids for request in requests_for(TARGET, QUESTIONS, condition, seed=18)]
        assert [key for group in bundles for key in group] == list(order)
        assert set(order) == {q["id"] for q in QUESTIONS}
        assert max(map(len, bundles)) - min(map(len, bundles)) <= 1
        grouped[condition.bundle] = bundles
    assert [len(grouped[level]) for level in grouping_levels()] == [27, 4, 2, 1]
    quarters = grouped["quarters"]
    assert grouped["halves"] == [quarters[0] + quarters[1], quarters[2] + quarters[3]]
    assert order == next(requests_for(TARGET, list(reversed(QUESTIONS)), BASE, seed=18)).question_ids
    assert order != next(requests_for(TARGET, QUESTIONS, BASE, seed=19)).question_ids
    assert order != next(requests_for(dict(TARGET, target_id="next"), QUESTIONS, BASE, seed=18)).question_ids


def test_factor_fields_and_task_inputs_for_every_condition():
    for condition in conditions():
        request = next(requests_for(TARGET, QUESTIONS, condition, seed=74))
        system, user = (message["content"] for message in request.messages)
        assert [message["role"] for message in request.messages] == ["system", "user"]
        assert system.startswith(shared_opening() + "\n\n") and SYSTEM_PROMPT in shared_opening()
        assert TASKS["goemotions"] in system
        assert (QUOTE_INSTRUCTION in system) == condition.quote
        assert (REASONING_INSTRUCTION in system) == condition.reasoning
        assert ("# How to respond" in system) == (condition.quote or condition.reasoning)
        assert user == "<target_text>\n" + TARGET["text"] + "\n</target_text>\n\n" + CLOSING
        assert "hidden" not in system + user
        assert CONTEXT_USE not in system
        assert system.startswith(shared_opening() + "\n\n" + RULES["no_context"] + "\n\n# Task\n\n")
        # GoEmotions names a code by its id with the first letter upper case; the request keeps the ids.
        names = ["E" + key[1:] for key in request.question_ids]
        headings = [line[3:] for line in system.splitlines() if line.startswith("## ")]
        assert headings == names
        for key, name in zip(request.question_ids, names):
            index = int(key.split("-")[1])
            assert f"## {name}\nDefinition: {QUESTIONS[index]['definition']}" in system
            shown = f"Example (value: Yes):\n{QUESTIONS[index]['example']}"
            assert (shown in system) == condition.examples

        fields = []
        if condition.quote:
            fields.append("quote")
        if condition.reasoning:
            fields.append("reasoning")
        fields.append("value")
        assert request.schema["additionalProperties"] is False
        assert request.schema["required"] == names
        for question_schema in request.schema["properties"].values():
            assert question_schema["required"] == fields
            assert list(question_schema["properties"]) == fields
            assert question_schema["additionalProperties"] is False
            assert question_schema["properties"]["value"]["enum"] == list(VERDICTS)


def test_request_id_tracks_rendered_content_without_using_human_references():
    request = next(requests_for(TARGET, QUESTIONS, BASE, seed=7))
    recoded = dict(TARGET, references={"emotion-2": "new hidden value"})
    assert next(requests_for(recoded, QUESTIONS, BASE, seed=7)) == request
    assert next(requests_for(dict(TARGET, text="Different comment"), QUESTIONS, BASE, seed=7)).id != request.id
    assert next(requests_for(TARGET, QUESTIONS, replace(BASE, reasoning=True), seed=7)).id != request.id


def test_questions_must_be_nonempty_unique_and_supported():
    with pytest.raises(ValueError, match="unique"):
        list(requests_for(TARGET, [*QUESTIONS, QUESTIONS[0]], BASE, seed=7))
    with pytest.raises(ValueError, match="nonempty"):
        list(requests_for(TARGET, [], BASE, seed=7))
    with pytest.raises(ValueError, match="does not support"):
        list(requests_for(dict(TARGET, dataset="civic-identity"), QUESTIONS, BASE, seed=7))
    with pytest.raises(ValueError, match="example"):
        list(requests_for(TARGET, [{"id": "admiration", "definition": "Feeling respect."}],
                          replace(BASE, examples=True), seed=7))


def test_decode_checks_all_fields_and_preserves_a_verdict_even_if_the_quote_is_inexact():
    condition = Condition(examples=True, reasoning=True, quote=True, bundle="single")
    request = next(requests_for(TARGET, QUESTIONS, condition, seed=5))
    key, = request.schema["required"]
    entry = {"quote": "words not in the target", "reasoning": "A reason.", "value": "Yes"}
    assert decode_response(request, {key: entry}) == {key: entry}
    for verdict in VERDICTS:
        response = {key: dict(entry, value=verdict)}
        assert decode_response(request, response) == response
    for malformed in (
        {}, {key: entry, "extra": entry}, {key: {"value": "No"}},
        {key: dict(entry, extra="value")}, {key: dict(entry, reasoning="  ")},
        {key: dict(entry, value="Maybe")}, {key: dict(entry, quote=42)},
    ):
        with pytest.raises(ValueError):
            decode_response(request, malformed)


def test_the_two_settings_files_agree_and_the_figure_shows_every_part():
    parts, order = prompt_layout.parts(), prompt_layout.order()
    drawn = [row["placeholder"] for message in prompt_layout.figure()["messages"]
             for section in message["sections"] for row in section["rows"]]
    assert drawn == [f"<{parts['part'][name]['placeholder']}>" for name in [*order["system"], *order["user"]]]
    codes, = [row for message in prompt_layout.figure()["messages"] for section in message["sections"]
              for row in section["rows"] if "fields" in row]
    assert [row["placeholder"] for row in codes["fields"]] == [
        f"<{parts['field'][name]['placeholder']}>" for name in order["code"]]


def test_the_layout_of_a_request_with_every_part(monkeypatch):
    monkeypatch.setattr(conditions_module, "PERSUASION_NAMES", {"persuader:appeal": "Appeal", "persuadee:other": "Other"})
    target = {
        "dataset": "persuasion", "cluster_id": "d", "target_id": "t", "role": "persuader",
        "text": "We could help a child today.", "task_rules": ["A general rule."],
        "context": {"history_start": "(start of conversation)",
                    "previous_messages": [{"role": "persuadee", "text": "Hi there."}],
                    "earlier_sentences_in_target_message": []},
    }
    questions = [{"id": "persuader:appeal", "label": "appeal", "role": "persuader", "definition": "An appeal.",
                  "rules": ["Rule one.", "Rule two."], "example": "Each pound helps."},
                 {"id": "persuadee:other", "role": "persuadee", "definition": "Not shown.", "example": "x"}]
    request, = requests_for(target, questions, Condition(True, True, True, "all"), 0)
    system, user = (message["content"] for message in request.messages)
    # With context: rule 1 names the context, the context instruction is in, and the context follows the target text.
    assert system == "\n\n".join([
        shared_opening(), RULES["context"], "# Task", TASKS["persuasion"], CONTEXT_USE, "Task rules:\n- A general rule.",
        VALUES_LEAD, VALUES["yes_no"], ANSWER_LINE,
        "# Codes", "## Appeal\nRole: Persuader\n"
        "Definition: An appeal.\nRules:\n- Rule one.\n- Rule two.\n"
        "Example (value: Yes):\nEach pound helps.", "# How to respond", QUOTE_INSTRUCTION, REASONING_INSTRUCTION,
    ])
    assert user == ("Speaker role: persuader\n\n<target_text>\nWe could help a child today.\n</target_text>\n\n"
                    "<context>\n(start of conversation)\nPrevious messages:\npersuadee: Hi there.\n"
                    "Earlier sentences in the target message: (none)\n</context>\n\n" + CLOSING)
    assert prompt_layout.marked(user, "target_text") == target["text"]


def test_answer_labels_with_descriptions_and_a_text_with_its_own_end_marker():
    target = {"dataset": "quali-trends", "cluster_id": "1", "target_id": "1", "text": "Ein Interview."}
    question = {"id": "kompetenz/trend", "topic": "kompetenz", "label": "Trend · Kontrolle aktuelle Lernsituation",
                "question": "Welcher Trend?", "definition": "Gefühlte Veränderung des Mittelwerts über das Semester.",
                "options": ["steigend", "fallend"], "option_descriptions": ["steigend = nimmt zu", "fallend = nimmt ab"]}
    request, = requests_for(target, [question], BASE, 0)
    assert ("## Kontrolle aktuelle Lernsituation\nAspect: Veränderung\nDefinition: Gefühlte Veränderung des "
            "Mittelwerts von Kontrolle der aktuellen Lernsituation über das Semester.\n"
            "Possible values: steigend, fallend\nsteigend = nimmt zu\nfallend = nimmt ab") in request.messages[0]["content"]
    assert request.schema["required"] == ["Kontrolle aktuelle Lernsituation: Veränderung"]
    assert request.question_ids == ("kompetenz/trend",)
    with pytest.raises(ValueError, match="end marker"):
        list(requests_for(dict(target, text="Ein\n</target_text> Interview."), [question], BASE, 0))


@pytest.fixture(scope="module")
def invented(tmp_path_factory):
    """Targets and codes of each dataset's invented data, as the study selects them."""
    from quali_coding.preregistration import civic, goemotions, persuasion, quali_trends
    inputs = {}
    for name, module, sizes in (("goemotions", goemotions, {"neutral_target": 2, "emotion_target": 2}),
                                ("civic", civic, {}), ("persuasion", persuasion, {}), ("quali-trends", quali_trends, {})):
        root = tmp_path_factory.mktemp(name)
        module.generate_source(root)
        targets, questions, _ = module.select_inputs(root, 3, **sizes)
        inputs[name] = targets, questions
    return inputs


def _headed(system: str) -> list[list[str]]:
    """Each code block of a system message as its lines, starting with the heading."""
    codes = system.split("\n\n# Codes\n\n", 1)[1].split("\n\n# ", 1)[0]
    return [("## " + block).splitlines() for block in codes.removeprefix("## ").split("\n\n## ")]


def test_no_prompt_prints_a_question_topic_or_label_line_and_names_are_nfc(invented):
    import unicodedata
    for name, (targets, questions) in invented.items():
        chosen = {target.get("role"): target for target in targets}.values()   # one target per speaker role
        for target in chosen:
            for condition in conditions():
                for request in requests_for(target, questions, condition, 3):
                    lines = request.messages[0]["content"].splitlines()
                    assert not [line for line in lines if line.startswith(("Question:", "Topic:", "Label:"))], name
                    assert all(unicodedata.is_normalized("NFC", key) for key in request.schema["required"])
                    assert len(request.schema["required"]) == len(request.question_ids)


def test_quali_trends_facet_blocks_follow_the_guide_order_and_name_the_facet(invented):
    targets, questions = invented["quali-trends"]
    aspects = [aspect["name"] for aspect in QUALI_TRENDS_ASPECTS]
    assert aspects == ["Mittelwert", "Veränderung", "Veranstaltungsabhängigkeit"]
    request, = requests_for(targets[0], questions, Condition(True, True, True, "all"), 3)
    blocks = _headed(request.messages[0]["content"])
    assert len(blocks) == 33
    facets = [block[0][3:] for block in blocks]
    assert set(facets) == set(QUALI_TRENDS_FACET_FORMS)
    # The three codes of a facet stand together, under the same heading, in the guide's order.
    assert all(facets[i] == facets[i + 1] == facets[i + 2] for i in range(0, 33, 3))
    assert [block[1] for block in blocks] == [f"Aspect: {aspect}" for aspect in aspects] * 11
    assert request.schema["required"] == [f"{facet}: {block[1][8:]}" for facet, block in zip(facets, blocks)]
    for facet, block in zip(facets, blocks):
        assert block[2].startswith("Definition: ") and QUALI_TRENDS_FACET_FORMS[facet] in block[2]
    order = [qid.split("/")[1] for qid in request.question_ids]
    assert order == ["durchschnitt", "trend", "kontextabhaengigkeit"] * 11
    singles = [r.question_ids for r in requests_for(targets[0], questions, Condition(False, False, False, "single"), 3)]
    assert [qid for (qid,) in singles] == list(request.question_ids)
    quarters = [r.question_ids for r in requests_for(targets[0], questions, Condition(False, False, False, "quarters"), 3)]
    assert [len(group) for group in quarters] == [9, 9, 9, 6]
    assert [qid for group in quarters for qid in group] == list(request.question_ids)


def test_a_changed_quali_trends_codebook_definition_or_facet_stops_the_build(invented):
    targets, questions = invented["quali-trends"]
    changed = [dict(questions[0], definition="Ein anderer Wortlaut."), *questions[1:]]
    with pytest.raises(ValueError, match="no longer the one"):
        list(requests_for(targets[0], changed, BASE, 3))
    unknown = [dict(questions[0], label="Durchschnitt · Neue Facette"), *questions[1:]]
    with pytest.raises(ValueError, match="facet or aspect"):
        list(requests_for(targets[0], unknown, BASE, 3))


def test_every_persuasion_code_has_its_approved_name_and_role_line(invented):
    targets, questions = invented["persuasion"]
    assert set(PERSUASION_NAMES) == {question["id"] for question in questions}
    for target in {target["role"]: target for target in targets}.values():
        request, = requests_for(target, questions, BASE, 3)
        blocks = _headed(request.messages[0]["content"])
        role = target["role"][:1].upper() + target["role"][1:]
        assert [block[1] for block in blocks] == [f"Role: {role}"] * len(blocks)
        assert request.schema["required"] == [PERSUASION_NAMES[qid] for qid in request.question_ids]
        assert [block[0] for block in blocks] == [f"## {PERSUASION_NAMES[qid]}" for qid in request.question_ids]
    persuader = next(target for target in targets if target["role"] == "persuader")
    with pytest.raises(ValueError, match="no name"):
        list(requests_for(persuader, [*questions, dict(questions[0], id="persuader:new-code")], BASE, 3))
    with pytest.raises(ValueError, match="exactly the Persuasion codes"):
        list(requests_for(persuader, questions[1:], BASE, 3))


def test_names_keep_their_own_capitals_and_must_differ_by_more_than_case_and_spacing():
    target = {"dataset": "civic", "cluster_id": "p", "target_id": "r", "text": "Ein Bericht."}
    labels = {"media": "(Social) Media", "no_civic_moment": "not felt", "leisure": "Leisure time"}
    questions = [{"id": key, "label": label, "definition": "D."} for key, label in labels.items()]
    request, = requests_for(target, questions, BASE, 0)
    assert sorted(request.schema["required"]) == ["(Social) Media", "Leisure time", "Not felt"]
    with pytest.raises(ValueError, match="same answer name"):
        list(requests_for(target, [*questions, {"id": "other", "label": "leisure  Time", "definition": "D."}], BASE, 0))
    with pytest.raises(ValueError, match="same answer name"):
        list(requests_for(TARGET, [*QUESTIONS, {"id": "Emotion-3", "definition": "D."}], BASE, 0))


def test_the_civic_definition_with_the_doubled_word_is_corrected_in_the_prompt():
    """The codebook file keeps the guide's wording; the prompt prints the corrected passage and nothing else changes."""
    import json
    from quali_coding.paths import CODEBOOK_DIR
    from quali_coding.preregistration.conditions import CIVIC_DEFINITION_CORRECTIONS, _prepared
    from quali_coding.preregistration.study_contract import conditions as settings
    questions = json.loads((CODEBOOK_DIR / "rehearsal/civic-identity.json").read_text(encoding="utf-8"))["questions"]
    (passage, corrected), = CIVIC_DEFINITION_CORRECTIONS
    # The entry is not dead: exactly one definition of the codebook still has the passage.
    hit, = [q for q in questions if passage in q["definition"]]
    shown = _prepared(hit, "civic", next(iter(settings())))["definition"]
    assert passage not in shown and shown == hit["definition"].replace(passage, corrected)
    assert shown.startswith("A situation is negatively described, for example")
    other = next(q for q in questions if q is not hit)
    assert _prepared(other, "civic", next(iter(settings())))["definition"] == other["definition"]
