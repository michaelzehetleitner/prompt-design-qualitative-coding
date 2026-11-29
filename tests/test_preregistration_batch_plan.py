import json

import pytest

from quali_coding.preregistration.stage_batch_plan import measure as _measure
from quali_coding.providers.batch_format import BatchLines, KnownMessages, batch_item, study_client
from study_common.llm_batch.batch import MeteredBatch
from study_common.coder_stage_io import artifact, write_record


MODEL, CAP = "gpt-6-luna", 16384
LINES = BatchLines(MODEL, "none", CAP)


def measure(*args, **kwargs):
    return _measure(*args, answer_token_cap=CAP, **kwargs)


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _request(number):
    fields = _object({
        "reasoning": {"type": "string"},
        "value": {"type": "string", "enum": ["Yes", "No", "not enough information"]},
    })
    return {
        "id": f"{number:064x}",
        "data_origin": "synthetic",
        "dataset": "goemotions",
        "target_id": f"fiction-{number}",
        "condition_id": "fictional-visible-reasoning",
        "question_ids": ["zeta", "alpha"],
        "messages": [
            {"role": "system", "content": "Code this fictional text."},
            {"role": "user", "content": "Explain each verdict.\nFictional text: Café 🍐."},
        ],
        "schema": _object({"zeta": fields, "alpha": fields}),
    }


def _write_prompts(path, rows):
    with artifact(path) as stream:
        for row in rows:
            write_record(stream, row)


def test_measured_line_is_the_shared_chat_request_in_experimental_order():
    row = _request(1)
    encoded = LINES.line(row)
    assert isinstance(encoded, bytes)
    assert encoded.endswith(b"\n") and encoded.count(b"\n") == 1
    assert "Café 🍐".encode("utf-8") in encoded
    wrapped = json.loads(encoded)
    assert set(wrapped) == {"custom_id", "method", "url", "body"}
    assert (wrapped["method"], wrapped["url"]) == ("POST", "/v1/chat/completions")
    # The provider sees the shared code's request key, not the study's ID.
    assert len(wrapped["custom_id"]) == 32 and wrapped["custom_id"] != row["id"]
    body = wrapped["body"]
    assert body["model"] == MODEL and body["reasoning_effort"] == "none"
    assert body["messages"] == row["messages"] and body["max_completion_tokens"] == CAP
    assert not {"temperature", "tools", "input", "text"} & body.keys()
    fmt = body["response_format"]
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["name"] and fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"] == row["schema"]
    assert list(fmt["json_schema"]["schema"]["properties"]) == ["zeta", "alpha"]
    assert list(fmt["json_schema"]["schema"]["properties"]["zeta"]["properties"]) == ["reasoning", "value"]


def test_measured_line_equals_the_line_the_shared_code_writes(tmp_path):
    row = _request(1)
    shared = MeteredBatch(study_client(None, MODEL, "none", CAP), stage="measure", work_directory=tmp_path,
                          validate_messages=KnownMessages([row]), max_output_tokens=CAP)
    body, key, _ = shared.request_plan(batch_item(row))
    shared._add_planned(key, body, 0)
    shared._close_planned()
    written = [path.read_bytes() for path in tmp_path.glob("requests-*.jsonl")]
    assert written == [LINES.line(row)]


def test_message_check_refuses_messages_of_no_study_request():
    check = KnownMessages([_request(1)])
    check(_request(1)["messages"])
    with pytest.raises(ValueError, match="does not belong"):
        check(_request(2)["messages"][:1] + [{"role": "user", "content": "Something else."}])


def test_measure_uses_first_count_or_byte_limit_and_counts_final_partial_file(tmp_path):
    prompts, output = tmp_path / "requests.jsonl.gz", tmp_path / "plan.json"
    rows = [_request(i) for i in range(5)]
    _write_prompts(prompts, rows)
    sizes = [len(LINES.line(row)) for row in rows]
    assert len(set(sizes)) == 1
    line_bytes = sizes[0]
    for byte_limit, expected in (
        (3 * line_bytes, {1: (5, line_bytes), 2: (3, 2 * line_bytes), 5: (2, 3 * line_bytes)}),
        (3 * line_bytes - 1, {1: (5, line_bytes), 2: (3, 2 * line_bytes), 5: (3, 2 * line_bytes)}),
    ):
        measure(prompts, output, MODEL, "none", [1, 2, 5], byte_limit)
        summary = json.loads(output.read_bytes())
        assert summary["requests"] == len(rows)
        assert summary["endpoint"] == "/v1/chat/completions" and summary["answer_token_cap"] == CAP
        assert {c["max_requests"]: (c["files"], c["largest_file_bytes"]) for c in summary["candidates"]} == expected


def test_measure_rejects_one_line_that_exceeds_the_byte_limit(tmp_path):
    prompts, output = tmp_path / "requests.jsonl.gz", tmp_path / "plan.json"
    small, large = _request(1), _request(2)
    large["messages"][1]["content"] += " Extra invented sentence."
    _write_prompts(prompts, [small, large])
    with pytest.raises(ValueError):
        measure(prompts, output, MODEL, "none", [10], len(LINES.line(large)) - 1)


def test_batch_plan_rejects_duplicate_request_ids(tmp_path):
    prompts, output = tmp_path / "requests.jsonl.gz", tmp_path / "plan.json"
    _write_prompts(prompts, [_request(1), _request(1)])
    with pytest.raises(ValueError, match="unique"):
        measure(prompts, output, MODEL, "none", [500], 10_000_000)
    assert not output.exists()


def test_main_layout_uses_the_fixed_requests_per_upload_file_and_answer_cap(tmp_path):
    prompts, output = tmp_path / "requests.jsonl.gz", tmp_path / "plan.json"
    rows = [_request(i) for i in range(5)]
    _write_prompts(prompts, rows)
    small = BatchLines(MODEL, "none", 64)
    line_bytes = len(small.line(rows[0]))
    _measure(prompts, output, MODEL, "none", [], 10 * line_bytes, answer_token_cap=64, requests_per_upload_file=2)
    summary = json.loads(output.read_bytes())
    assert summary["answer_token_cap"] == 64 and summary["requests_per_upload_file"] == 2
    assert summary["upload_limit_bytes"] == 10 * line_bytes and "candidates" not in summary
    assert summary["rehearsal_layout"] == {"max_requests": 2, "files": 3, "largest_file_bytes": 2 * line_bytes}
    with pytest.raises(ValueError, match="either the main run's requests per upload file or candidate sizes"):
        _measure(prompts, output, MODEL, "none", [3], 10 * line_bytes, answer_token_cap=64,
                 requests_per_upload_file=2)
