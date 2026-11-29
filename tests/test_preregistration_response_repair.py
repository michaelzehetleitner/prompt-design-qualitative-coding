from copy import deepcopy
import json

import pytest

from quali_coding.preregistration.response_repair import repair_response
from quali_coding.preregistration.study_contract import Request, decode_response


def request(*ids, evidence=False, allowed=("Yes", "No", "not enough information")):
    fields = {name: {"type": "string"} for name in (("quote", "reasoning") if evidence else ())}
    fields["value"] = {"type": "string", "enum": list(allowed)}
    entry = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    schema = {"type": "object", "properties": dict.fromkeys(ids, entry), "required": list(ids),
              "additionalProperties": False}
    return Request("fixture", tuple(ids), [], schema)


def test_fence_trailing_commas_and_spelling_preserve_all_evidence_characters():
    req = request("Mood", evidence=True)
    quote = '  Her words were "Blue, }", then \\ the note says [,]. \n  '
    why = "  Mixed CASE\tand  spaces,]  "
    entry = {" Quote ": quote, "REASONING": why, " value ": "  NOT   ENOUGH\t Information  "}
    inner = json.dumps(entry, ensure_ascii=False)
    raw = "  ```JSON\r\n" + '{" mood  ":' + inner[:-1] + ", }, }\r\n``` \t"
    result = repair_response(req, raw)
    assert result == ({"Mood": {"quote": quote, "reasoning": why, "value": "not enough information"}}, [
        "removed_json_fence", "removed_trailing_commas", "normalized_question_ids",
        "normalized_field_names", "normalized_verdicts",
    ])
    assert decode_response(req, result[0]) == result[0]


def test_explicit_question_list_is_joined_by_ids_even_in_reversed_order():
    req = request("first", "second")
    raw = [{" SECOND ": {"Value": "no"}}, {"First": {"value": "Yes"}}]
    original = deepcopy(raw)
    answers, changes = repair_response(req, raw)
    assert answers == {"first": {"value": "Yes"}, "second": {"value": "No"}}
    assert changes == ["unwrapped_explicit_question_list", "normalized_question_ids",
                       "normalized_field_names", "normalized_verdicts"]
    assert raw == original
    assert repair_response(req, answers) == (answers, [])


def test_only_unambiguous_single_answer_can_omit_the_outer_id_and_use_field_aliases():
    req = request("only", evidence=True)
    raw = {" ANSWER ": "no", "Rationale": "My  original  reasoning.", "quotation": " Direct QUOTE. "}
    decoded, changes = repair_response(req, raw)
    assert decoded == {"only": {"quote": raw["quotation"], "reasoning": raw["Rationale"], "value": "No"}}
    assert changes == ["added_single_question_wrapper", "mapped_field_aliases", "normalized_verdicts"]
    assert repair_response(request("a", "b", evidence=True), raw) is None
    assert repair_response(req, [{**raw}]) is None
    assert repair_response(req, {**raw, "value": "No"}) is None
    assert repair_response(req, {**raw, "quote": raw["quotation"]}) is None
    assert repair_response(request("only"), {"only": {"answer": "Yes", "rationale": "Extra."}}) is None


@pytest.mark.parametrize("raw", [
    '{"q":{"value":"Yes","value":"No"}}',
    '{"q":{"value":"Yes"},"q":{"value":"Yes"}}',
    '{"q":{"value":"Yes"," VALUE ":"Yes"}}',
    [{"q": {"value": "Yes"}}, {" Q ": {"value": "Yes"}}],
    {"q": {"value": "yes", "confidence": "certain"}},
    {"q": {"value": True}},
    {"q": {"value": "probably yes"}},
    {"q": {"value": "answer"}},
    {"q": {"answer": "yes", "rationale": "support"}},
    {"answer": {"value": "Yes"}},
    {"q": {}},
    {"q": {"quote": "A supportive quote."}},
    {"x": {"value": "Yes"}},
    ["Yes"],
    ["q", "Yes"],
    [{"id": "q", "answer": "Yes"}],
    "The answer is yes.",
    'Here it is: ```json\n{"q":{"value":"Yes"}}\n```',
    "```python\n{'q': {'value': 'Yes'}}\n```",
    '{"q":{"value":"Yes"}} plus some text',
    '{"q":{"value":"Yes"}} {"q":{"value":"No"}}',
    "[" * 3000 + "]" * 3000,
    None,
])
def test_unknown_ambiguous_or_missing_information_remains_unscorable(raw):
    assert repair_response(request("q"), raw) is None


def test_exact_values_can_remain_distinct_even_when_casefolding_would_be_ambiguous():
    allowed = ("Strong", "STRONG", "Weak")
    req = request("Q", "q", allowed=allowed)
    exact = {"Q": {"value": "Strong"}, "q": {"value": "STRONG"}}
    assert repair_response(req, exact) == (exact, [])
    assert repair_response(req, {" q ": exact["Q"], "q": exact["q"]}) is None
    assert repair_response(req, {"Q": {"value": "strong"}, "q": exact["q"]}) is None


def test_integer_representation_requires_an_exact_registered_label():
    req = request("Average", allowed=("1", "1-2", "2"))
    answer, edits = repair_response(req, {"Average": {"answer": 1}})
    assert answer == {"Average": {"value": "1"}} and "stringified_integer_verdict" in edits
    assert repair_response(req, {"Average": {"answer": True}}) is None
    assert repair_response(req, {"Average": {"answer": 1.5}}) is None
    assert repair_response(req, {"Average": {"answer": "1.5"}}) is None
    assert repair_response(req, {"Average": {"answer": "1–2"}}) is None
    assert repair_response(req, {"Average": {"answer": " 1-2 "}})[0]["Average"]["value"] == "1-2"
