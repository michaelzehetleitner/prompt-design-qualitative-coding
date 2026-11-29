"""The sending command's answers as the answer records the scoring reads (stage_sent_answers.py):
each case of the results records, and an offline run from sending (the shared package's fake Batch API) through the
conversion to the scoring step."""
import csv
import gzip
import json
from pathlib import Path
import sys

import pytest
import study_common
from study_common.coder_stage_io import artifact, records, write_record

from quali_coding.preregistration import stage_prompts, stage_score
from quali_coding.preregistration.send_batches import send
from quali_coding.preregistration.stage_answers import fictional_reply
from quali_coding.preregistration.stage_sent_answers import answer_record, convert
from quali_coding.preregistration.study_contract import (FAILED_JUDGMENT, NOT_RUN_JUDGMENT, PROVIDER_NOT_RUN,
                                                         RESPONSE_FAILURE, Request)

RETRIES = 2
VALID = {"joy": {"reasoning": "r", "value": "Yes"}}
SCHEMA = {"type": "object", "required": ["joy"], "additionalProperties": False, "properties": {"joy": {
    "type": "object", "required": ["reasoning", "value"], "additionalProperties": False,
    "properties": {"reasoning": {"type": "string"},
                   "value": {"type": "string", "enum": ["Yes", "No", "not enough information"]}}}}}
REQUEST = Request("id-a", ("joy",), [], SCHEMA)


def _attempt(round_number, failure=None, text="{}", via="batch", ran=True):
    """One attempt as the sending command records it; ``ran`` False: the provider did not run it."""
    return {"round": round_number, "status": "generated" if ran else None, "failure": failure if ran else None,
            "text": text if ran else None, "provider_failure": None if ran else "batch request not_processed",
            "via": via}


def _result(status, attempts, response=None, repair=None):
    return {"id": "id-a", "data_origin": "real", "status": status, "response": response, "repair": repair,
            "attempts": attempts}


def _scored(record):
    """What the scoring step makes of the answer record (it checks attempts, numbering and repair)."""
    return stage_score._answer_to_score(REQUEST, record, RETRIES, True)


def test_a_valid_first_answer():
    record = answer_record(_result("usable", [_attempt(0)], VALID), RETRIES, True)
    assert record == {"id": "id-a", "data_origin": "real", "max_retries": RETRIES, "repair_before_retry": True,
                      "response_status": "valid", "attempts": 1, "failed_attempts": [], "repair": None,
                      "response": VALID}
    assert _scored(record) == (VALID, {})


def test_a_valid_answer_after_unusable_ones_keeps_them_numbered_from_one():
    attempts = [_attempt(0, "provider answer status 'incomplete' (length)", None), _attempt(1, "not JSON", "no"),
                _attempt(2)]
    record = answer_record(_result("usable", attempts, VALID), RETRIES, True)
    assert record["attempts"] == 3 and record["response_status"] == "valid"
    assert record["failed_attempts"] == [
        {"attempt": 1, "reason": "provider answer status 'incomplete' (length)", "raw_response": None},
        {"attempt": 2, "reason": "not JSON", "raw_response": "no"}]
    assert _scored(record) == (VALID, {})


def test_a_repair_names_the_accepted_attempt():
    fenced = "```json\n" + json.dumps(VALID) + "\n```"
    attempts = [_attempt(0, "not JSON", "no"), _attempt(1, text=fenced)]
    repair = {"reason": "Expecting value", "operations": ["removed_json_fence"]}
    record = answer_record(_result("usable", attempts, VALID, repair), RETRIES, True)
    assert record["repair"] == {"attempt": 2, "reason": "Expecting value", "operations": ["removed_json_fence"],
                                "raw_response": fenced}
    assert _scored(record) == (VALID, {"repaired_request_id": "id-a", "repaired_attempt": 2,
                                       "repair_operations": '["removed_json_fence"]'})


def test_unusable_on_every_attempt_is_a_response_failure():
    attempts = [_attempt(n, "not JSON", "no") for n in range(1 + RETRIES)]
    record = answer_record(_result("unusable", attempts), RETRIES, True)
    assert record["response_status"] == RESPONSE_FAILURE and record["attempts"] == 3
    assert [row["attempt"] for row in record["failed_attempts"]] == [1, 2, 3]
    assert _scored(record) == (None, {})


@pytest.mark.parametrize("attempts, answered", [
    ([_attempt(0, ran=False)], 0),                                                   # never ran
    ([_attempt(0, ran=False), _attempt(0, ran=False, via="direct")], 0),             # nor on its own
    ([_attempt(0, "not JSON", "no"), _attempt(1, ran=False)], 1),                    # an answer, then no retry
])
def test_a_request_the_provider_never_ran_is_recorded_as_not_run(attempts, answered):
    record = answer_record(_result("provider_failure", attempts), RETRIES, True)
    assert record["response_status"] == PROVIDER_NOT_RUN and record["attempts"] == answered
    assert record["response"] is None and record["repair"] is None
    assert _scored(record) == (None, {})


def test_attempts_sent_on_their_own_continue_the_numbering():
    # Round 1 was not run in batch; the same round was then sent on its own and answered.
    attempts = [_attempt(0, "not JSON", "no"), _attempt(1, ran=False), _attempt(1, via="direct")]
    record = answer_record(_result("usable", attempts, VALID), RETRIES, True)
    assert record["attempts"] == 2 and [row["attempt"] for row in record["failed_attempts"]] == [1]
    assert _scored(record) == (VALID, {})


def test_scoring_refuses_a_not_run_record_without_an_attempt_left():
    record = answer_record(_result("provider_failure", [_attempt(0, ran=False)]), RETRIES, True)
    with pytest.raises(ValueError, match="attempt left"):
        _scored({**record, "attempts": 1 + RETRIES,
                 "failed_attempts": [{"attempt": n, "reason": "r", "raw_response": None} for n in (1, 2, 3)]})


# The offline run: the fake provider lives in this repository's tests/test_llm_batch.py.
SHARED_TESTS = Path(study_common.__file__).resolve().parents[2] / "tests"


def test_sending_conversion_and_scoring_offline(tmp_path):
    if not (SHARED_TESTS / "test_llm_batch.py").exists():
        pytest.skip("study-common's tests (fake Batch API) are not available")
    sys.path.insert(0, str(SHARED_TESTS))
    from test_llm_batch import FakeBatchAPI  # noqa: E402
    from study_common.llm.ledger import BudgetLedger
    from quali_coding.providers.batch_format import study_client

    keys = ("joy", "grief")
    target = {"dataset": "goemotions", "cluster_id": "thread", "target_id": "comment",
              "text": "An invented comment.", "references": dict(zip(keys, ("Yes", "No")))}
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps({"data_origin": "synthetic", "dataset": "goemotions", "targets": [target],
                                    "questions": [{"id": k, "definition": k, "example": "Invented " + k}
                                                  for k in keys]}))
    rendered, prompts = tmp_path / "rendered.jsonl.gz", tmp_path / "requests.jsonl.gz"
    stage_prompts.render(selected, rendered, 1)
    # The fake provider tells requests apart by their first message, so each one starts with its id.
    requests = []
    with artifact(prompts) as stream:
        for request in records(rendered):
            first = {**request["messages"][0], "content": request["id"] + "\n" + request["messages"][0]["content"]}
            request = {**request, "messages": [first, *request["messages"][1:]]}
            requests.append(request)
            write_record(stream, request)
    by_prompt = {request["messages"][0]["content"]: request for request in requests}
    late, never, lost, fenced = (requests[n]["messages"][0]["content"] for n in (0, 1, 2, 3))

    fake = FakeBatchAPI()
    fake.expire = {lost: 2}  # not run in both batch submissions

    def answer(prompt):
        valid = json.dumps(fictional_reply(by_prompt[prompt], 1, "null"))
        if prompt == never or (prompt == late and fake.attempts[prompt] == 1):
            return "{}"
        return "```json\n" + valid + "\n```" if prompt == fenced else valid
    fake.answer = answer
    metered = study_client(BudgetLedger(tmp_path / "ledger.sqlite", "1.00"), "gpt-6-luna", "none", 64)
    metered.client = fake
    settings = {"model": "gpt-6-luna", "reasoning_effort": "none", "max_retries": RETRIES,
                "repair_before_retry": True, "not_run_max_resends": 1, "delete_files_at_provider": False}
    results = tmp_path / "goemotions-results.jsonl"
    sent = send(requests, settings, 64, stage="main", ledger_path=None, limit_usd=None, output=results,
                metered=metered, batch_options={"poll_initial_seconds": 0, "poll_max_seconds": 0,
                                                "sleep": lambda seconds: None})
    assert sent["answers"] == {"usable": len(requests) - 2, "unusable": 1, "provider_failure": 1}

    answers, scores = tmp_path / "responses.jsonl.gz", tmp_path / "judgments.csv.gz"
    counts = convert(results, answers, max_retries=RETRIES, repair_before_retry=True)
    assert counts == {"valid": len(requests) - 2, RESPONSE_FAILURE: 1, PROVIDER_NOT_RUN: 1}
    stage_score.score(selected, prompts, answers, scores, max_retries=RETRIES, repair_before_retry=True)
    with gzip.open(scores, "rt") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 32 * len(keys)

    def verdicts(index):
        return {row["verdict"] for row in rows
                if row["condition_id"] == requests[index]["condition_id"]
                and row["question_id"] in requests[index]["question_ids"]}
    assert verdicts(1) == {FAILED_JUDGMENT} and verdicts(2) == {NOT_RUN_JUDGMENT}
    assert not verdicts(0) & {FAILED_JUDGMENT, NOT_RUN_JUDGMENT}
    repaired = [row for row in rows if row["repaired_request_id"] == requests[3]["id"]]
    assert repaired and {row["repaired_attempt"] for row in repaired} == {"1"}
    assert {row["repair_operations"] for row in repaired} == {'["removed_json_fence"]'}
    assert sum(row["verdict"] == NOT_RUN_JUDGMENT for row in rows) == len(requests[2]["question_ids"])
