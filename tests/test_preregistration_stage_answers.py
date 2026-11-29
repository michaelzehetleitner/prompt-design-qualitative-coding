from copy import deepcopy
import json

import pytest

from quali_coding.preregistration import stage_answers
from quali_coding.preregistration.conditions import Condition, requests_for
from study_common.coder_stage_io import artifact, records, write_record


def _requests():
    questions = [{"id": "joy", "definition": "Joy.", "example": "It was lovely."}]
    rows = []
    for i in range(3):
        target = {"dataset": "goemotions", "cluster_id": "thread", "target_id": str(i), "text": f"Invented post {i}."}
        request, = requests_for(target, questions, Condition(True, True, True, "all"), 2)
        rows.append({
            "id": request.id, "data_origin": "synthetic", "messages": request.messages, "schema": request.schema,
        })
    return rows


def _write(path, rows):
    with artifact(path) as f:
        for row in rows:
            write_record(f, row)


def test_reuses_only_unchanged_requests_preserves_input_order_and_cold_bytes(tmp_path, monkeypatch):
    prompts, replies, cold = [tmp_path / f"{name}.jsonl.gz" for name in ("prompts", "replies", "cold")]
    rows = _requests()
    _write(prompts, rows)
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 3, "reused": 0}
    base = replies.read_bytes()
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 0, "reused": 3}
    assert replies.read_bytes() == base

    # Keep the original id on purpose: equal metadata cannot hide changed model input.
    original = stage_answers.fictional_reply
    calls = []

    def counted(request, seed, scenario):
        calls.append(request["id"])
        return original(request, seed, scenario)

    monkeypatch.setattr(stage_answers, "fictional_reply", counted)
    rows.reverse()
    rows[1]["messages"][0]["content"] += "\n\nAlternate fictional instruction."
    _write(prompts, rows)
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 1, "reused": 2}
    assert calls == [rows[1]["id"]]
    assert [a["id"] for a in records(replies)] == [r["id"] for r in rows]
    assert all(a["data_origin"] == "synthetic" for a in records(replies))
    stage_answers.generate(prompts, cold, 2, "planted")
    assert replies.read_bytes() == cold.read_bytes()
    # Changing the order of schema properties is visible to a generator.
    props = rows[0]["schema"]["properties"]["Joy"]["properties"]
    rows[0]["schema"]["properties"]["Joy"]["properties"] = dict(reversed(list(props.items())))
    _write(prompts, rows)
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 1, "reused": 2}


def test_changed_seed_scenario_or_generator_refreshes_all_replies(tmp_path, monkeypatch):
    prompts, replies = tmp_path / "p.gz", tmp_path / "r.gz"
    _write(prompts, _requests())
    for seed, scenario in ((2, "planted"), (3, "planted"), (3, "null")):
        assert stage_answers.generate(prompts, replies, seed, scenario)["generated"] == 3
    monkeypatch.setattr(stage_answers, "_generator_fingerprint", lambda: "changed implementation")
    assert stage_answers.generate(prompts, replies, 3, "null")["generated"] == 3


def test_added_removed_and_legacy_records(tmp_path):
    prompts, replies = tmp_path / "p.gz", tmp_path / "r.gz"
    rows = _requests()
    _write(replies, [{"id": r["id"], "response": {"legacy": True}} for r in rows])
    _write(prompts, rows[:2])
    assert stage_answers.generate(prompts, replies, 2, "planted")["reused"] == 0
    _write(prompts, rows[1:])
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 1, "reused": 1}
    assert [r["id"] for r in records(replies)] == [r["id"] for r in rows[1:]]


def test_bad_input_and_interruption_preserve_previous_archive(tmp_path, monkeypatch):
    prompts, replies = tmp_path / "p.gz", tmp_path / "r.gz"
    rows = _requests()
    _write(prompts, rows)
    stage_answers.generate(prompts, replies, 2, "planted")
    base = replies.read_bytes()
    non_synthetic = dict(rows[1], data_origin="real")
    for invalid in ([], [rows[0], rows[0]], [rows[0], non_synthetic], [dict(rows[1], data_origin=None)]):
        _write(prompts, invalid)
        with pytest.raises(ValueError):
            stage_answers.generate(prompts, replies, 2, "planted")
        assert replies.read_bytes() == base
    with pytest.raises(ValueError):
        stage_answers.fictional_reply(non_synthetic, 2, "planted")

    _write(prompts, rows)
    tampered = list(records(replies))
    broken = deepcopy(tampered)
    broken[0]["response"]["Joy"]["reasoning"] = "tampered"
    _write(replies, broken)
    with pytest.raises(ValueError, match="Changed cached"):
        stage_answers.generate(prompts, replies, 2, "planted")
    _write(replies, [dict(tampered[0], data_origin="real")])
    with pytest.raises(ValueError, match="synthetic previous"):
        stage_answers.generate(prompts, replies, 2, "planted")
    _write(replies, tampered)

    def fail(request, seed, scenario):
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(stage_answers, "fictional_reply", fail)
    with pytest.raises(RuntimeError, match="interruption"):
        stage_answers.generate(prompts, replies, 3, "planted")
    assert replies.read_bytes() == base


def test_malformed_text_then_incomplete_object_then_textual_success(tmp_path, monkeypatch):
    prompts, replies = tmp_path / "requests.gz", tmp_path / "answers.gz"
    request = _requests()[0]
    _write(prompts, [request])
    valid = stage_answers.fictional_reply(request, 2, "planted")
    malformed = '  {"Joy":\n'
    incomplete = {"Joy": {"value": "Yes"}}
    raw = iter([malformed, incomplete, json.dumps(valid)])
    calls = []

    def answer(record, seed, scenario):
        calls.append((deepcopy(record), seed, scenario))
        return next(raw)

    monkeypatch.setattr(stage_answers, "fictional_reply", answer)
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 1, "reused": 0}
    assert calls == [(request, 2, "planted")] * 3
    outcome, = records(replies)
    assert outcome["response_status"] == "valid" and outcome["response"] == valid
    assert outcome["attempts"] == 3
    failures = outcome["failed_attempts"]
    assert [failure["attempt"] for failure in failures] == [1, 2]
    assert [failure["raw_response"] for failure in failures] == [malformed, incomplete]
    assert outcome["failure_reasons"] == [failure["reason"] for failure in failures]
    assert "line" in failures[0]["reason"] and "fields" in failures[1]["reason"]
    archived = replies.read_bytes()
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 0, "reused": 1}
    assert replies.read_bytes() == archived and len(calls) == 3


def test_exhausted_attempts_keep_original_replies_and_are_reused(tmp_path, monkeypatch):
    prompts, replies = tmp_path / "requests.gz", tmp_path / "answers.gz"
    request = _requests()[0]
    _write(prompts, [request])
    # The provider reuses an object. Capture every failed attempt as it was at the time.
    shared = {"Joy": {"value": "unused"}}
    duplicate = '{"Joy":{},"Joy":{}}'
    calls = []

    def invalid(record, seed, scenario):
        calls.append(record["id"])
        if len(calls) == 3:
            return duplicate
        shared["Joy"]["value"] = str(len(calls))
        return shared

    monkeypatch.setattr(stage_answers, "fictional_reply", invalid)
    stage_answers.generate(prompts, replies, 2, "null")
    outcome, = records(replies)
    assert calls == [request["id"]] * 3
    assert outcome["response_status"] == "response_failure" and outcome["response"] is None
    assert outcome["attempts"] == len(outcome["failed_attempts"]) == 3
    assert [a["raw_response"] for a in outcome["failed_attempts"]] == [
        {"Joy": {"value": "1"}}, {"Joy": {"value": "2"}}, duplicate,
    ]
    assert "duplicate" in outcome["failure_reasons"][2]
    archived = replies.read_bytes()
    assert stage_answers.generate(prompts, replies, 2, "null") == {"generated": 0, "reused": 1}
    assert replies.read_bytes() == archived and len(calls) == 3
    outcome["failed_attempts"][0]["raw_response"]["Joy"]["value"] = "changed"
    _write(replies, [outcome])
    with pytest.raises(ValueError, match="Changed cached response"):
        stage_answers.generate(prompts, replies, 2, "null")


def test_provider_error_is_not_retried_as_a_formatting_failure(tmp_path, monkeypatch):
    prompts, replies = tmp_path / "requests.gz", tmp_path / "answers.gz"
    _write(prompts, _requests()[:1])
    calls = []

    def provider_error(*args):
        calls.append(1)
        raise ValueError("Invalid input to the generator")

    monkeypatch.setattr(stage_answers, "fictional_reply", provider_error)
    with pytest.raises(ValueError, match="Invalid input to the generator"):
        stage_answers.generate(prompts, replies, 2, "null")
    assert len(calls) == 1 and not replies.exists()


@pytest.mark.parametrize("unusable_first", [0, 1, 2])
def test_repair_stops_retries_and_preserves_cached_provenance(tmp_path, monkeypatch, unusable_first):
    prompts, replies = tmp_path / "p.gz", tmp_path / "a.gz"
    request = _requests()[0]
    _write(prompts, [request])
    valid = stage_answers.fictional_reply(request, 2, "planted")
    recoverable = deepcopy(valid)
    recoverable["Joy"]["answer"] = " yes "
    del recoverable["Joy"]["value"]
    expected = deepcopy(valid)
    expected["Joy"]["value"] = "Yes"
    calls = []

    def provider(record, seed, scenario):
        calls.append(record["id"])
        assert len(calls) <= unusable_first + 1, "An additional call could replace the first recoverable verdict"
        return {} if len(calls) <= unusable_first else recoverable

    monkeypatch.setattr(stage_answers, "fictional_reply", provider)
    stage_answers.generate(prompts, replies, 2, "planted")
    record, = records(replies)
    assert calls == [request["id"]] * (unusable_first + 1)
    assert record["response_status"] == "valid" and record["response"] == expected
    assert record["attempts"] == record["repair"]["attempt"] == len(calls)
    assert len(record["failed_attempts"]) == unusable_first
    assert record["repair"]["raw_response"] == recoverable
    assert set(record["repair"]["operations"]) == {"mapped_field_aliases", "normalized_verdicts"}
    archive = replies.read_bytes()
    assert stage_answers.generate(prompts, replies, 2, "planted") == {"generated": 0, "reused": 1}
    assert replies.read_bytes() == archive
