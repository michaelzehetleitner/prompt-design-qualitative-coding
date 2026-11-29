import json

import pytest

from quali_coding.preregistration.stage_batch_plan import measure
from quali_coding.providers.batch_format import BatchLines
from study_common.coder_stage_io import artifact, write_record
from quali_coding.preregistration.stage_pilot_result import calibrate


MODEL = "gpt-6-luna"
EFFORT = "none"
CAPS = {"pilot_answer_token_cap": 16384, "main_answer_token_cap_factor": 2}


def _prompt(key):
    return {
        "id": key,
        "data_origin": "synthetic",
        "messages": [{"role": "user", "content": "Invented café example."}],
        "schema": {
            "type": "object", "properties": {"label": {"type": "string"}},
            "required": ["label"], "additionalProperties": False,
        },
    }


def _jsonl(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def _upload(path, keys):
    # The pilot file holds the study requests themselves.
    _jsonl(path, [_prompt(key) for key in keys])


def _attempt(tokens=5, line_bytes=400, round_number=0, **changes):
    attempt = {"round": round_number, "label": "pilot", "provider_failure": None, "provider_resends": 0,
               "status": "generated", "finish_reason": "stop", "returned_model": MODEL + "-2026-11-15",
               "usage": {"input_tokens": 20, "output_tokens": tokens}, "text": '{"label":"café"}',
               "result_line_bytes": line_bytes, "failure": None, "repair": None}
    attempt.update(changes)
    return attempt


def _reply(key, tokens=5, line_bytes=400, attempts=None):
    """One record as send_batches.py writes it."""
    return {"id": key, "data_origin": "synthetic", "condition_id": "c", "endpoint": "/v1/chat/completions",
            "model": MODEL, "reasoning_effort": EFFORT, "answer_token_cap": 16384, "status": "usable",
            "response": {"label": "café"}, "repair": None,
            "attempts": attempts if attempts is not None else [_attempt(tokens, line_bytes)]}


def _download(path, rows, size=None):
    if size is not None:
        # Spread the measured first-round bytes over the records.
        for index, row in enumerate(rows):
            row["attempts"][0]["result_line_bytes"] = size // len(rows) + int(index < size % len(rows))
    _jsonl(path, rows)


def test_draft_prompts_hold_the_paid_pilot(tmp_path):
    upload, download, output = tmp_path / "pilot.jsonl", tmp_path / "result.jsonl", tmp_path / "size.json"
    _upload(upload, ["a"])
    summary = calibrate(upload, None, output, 1, 1000, 50_000_000, **CAPS, await_final_wording=True)
    assert summary["status"] == "awaiting final prompt wording" and summary["main_requests_per_batch"] is None
    _download(download, [_reply("a")])
    with pytest.raises(ValueError, match="final prompt wording"):
        calibrate(upload, download, output, 1, 1000, 50_000_000, **CAPS, await_final_wording=True)
    assert json.loads(output.read_bytes()) == summary


@pytest.mark.parametrize(("measured_bytes", "expected_limit"), [
    (12_500_000, 1000), (12_500_001, 999), (20_000_000, 625),
])
def test_decimal_threshold_uses_the_complete_uncompressed_download(tmp_path, measured_bytes, expected_limit):
    upload, download = tmp_path / "pilot.jsonl", tmp_path / "result.jsonl"
    keys = [f"pilot-{n}" for n in range(250)]
    _upload(upload, keys)
    _download(download, [_reply(key) for key in keys], size=measured_bytes)
    output = tmp_path / "calibration.json"
    summary = calibrate(upload, download, output, 250, 1000, 50_000_000, **CAPS)
    assert summary == json.loads(output.read_bytes()) == {
        "status": "calibrated", "pilot_requests": 250, "pilot_result_bytes": measured_bytes,
        "request_ceiling": 1000, "target_result_bytes": 50_000_000,
        "main_requests_per_batch": expected_limit, **CAPS,
        "pilot_longest_answer_tokens": 5, "main_answer_token_cap": 10,
    }


@pytest.mark.parametrize(("upload_keys", "result_keys", "error"), [
    (["a", "b"], ["a"], "one record per pilot request"),
    (["a", "b"], ["a", "b", "c"], "one record per pilot request"),
    (["a", "b"], ["b", "b"], "one record per pilot request"),
    (["a", "b"], ["b", "a"], "one record per pilot request"),
    (["a", "a"], ["a", "b"], "unique ID"),
    (["a"], ["a"], "number of requests"),
])
def test_pilot_requires_exact_id_coverage(tmp_path, upload_keys, result_keys, error):
    upload, download, output = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "limit.json"
    _upload(upload, upload_keys)
    _download(download, [_reply(key) for key in result_keys])
    with pytest.raises(ValueError, match=error):
        calibrate(upload, download, output, 2, 1000, 50_000_000, **CAPS)
    assert not output.exists()


@pytest.mark.parametrize(("changes", "error"), [
    ({"provider_failure": "batch request not_processed", "status": None}, "first round"),
    ({"status": None}, "first round"),
    ({"round": 1}, "first round"),
    ({"result_line_bytes": None}, "size of the provider's result line"),
    ({"result_line_bytes": 0}, "size of the provider's result line"),
    ({"returned_model": MODEL + "-other"}, "returned model"),
    ({"returned_model": None}, "returned model"),
    ({"finish_reason": "length"}, "pilot answer token cap"),
])
def test_provider_failure_or_mismatched_configuration_does_not_calibrate(tmp_path, changes, error):
    upload, download, output = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a"])
    _download(download, [_reply("a", attempts=[_attempt(**changes)])])
    with pytest.raises(ValueError, match=error):
        calibrate(upload, download, output, 1, 1000, 50_000_000, **CAPS)
    assert not output.exists()


def test_retried_answers_count_for_the_longest_answer_but_not_for_the_result_bytes(tmp_path):
    upload, download, output = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a"])
    attempts = [_attempt(40, 300, failure="not valid JSON"), _attempt(900, 5000, round_number=1)]
    _download(download, [_reply("a", attempts=attempts)])
    summary = calibrate(upload, download, output, 1, 1000, 50_000_000, **CAPS)
    assert summary["pilot_result_bytes"] == 300 and summary["pilot_longest_answer_tokens"] == 900


@pytest.mark.parametrize(("download_available", "upload_lines", "files", "largest_lines"), [
    (False, 8, 2, 5),  # Pending: the fixed request count binds.
    (False, 2, 4, 2),  # Pending: upload size binds.
    (True, 8, 2, 5),   # Measured: the pilot's smaller request count does not change the main layout.
    (True, 2, 4, 2),   # Measured: upload size still binds first.
])
def test_the_pilot_sizing_no_longer_controls_the_main_file_layout(
    tmp_path, download_available, upload_lines, files, largest_lines,
):
    upload, download = tmp_path / "pilot.jsonl", tmp_path / "result.jsonl"
    _upload(upload, ["a", "b"])
    if download_available:
        _download(download, [_reply("a"), _reply("b")], size=4000)
    calibration_file = tmp_path / "calibration.json"
    summary = calibrate(upload, download if download_available else None, calibration_file, 2, 5, 6000, **CAPS)
    assert summary["status"] == ("calibrated" if download_available else "awaiting pilot download")
    assert summary["main_requests_per_batch"] == (3 if download_available else None)
    assert summary["pilot_result_bytes"] == (4000 if download_available else None)

    prompts, layout_file = tmp_path / "prompts.jsonl.gz", tmp_path / "layout.json"
    with artifact(prompts) as stream:
        for key in "abcdefgh":
            write_record(stream, _prompt(key))
    # The main run's layout takes its fixed sizes from the settings, here 5 requests per upload file and
    # the pilot cap as answer cap; the pilot's sizing file is not an input.
    cap = CAPS["pilot_answer_token_cap"]
    line_bytes = len(BatchLines(MODEL, EFFORT, cap).line(_prompt("a")))
    measure(prompts, layout_file, MODEL, EFFORT, [], upload_lines * line_bytes,
            answer_token_cap=cap, requests_per_upload_file=5)
    layout = json.loads(layout_file.read_bytes())
    assert layout["requests"] == 8 and layout["answer_token_cap"] == cap
    assert layout["upload_limit_bytes"] == upload_lines * line_bytes
    assert layout["requests_per_upload_file"] == 5 and "calibration" not in layout
    assert layout["rehearsal_layout"] == {
        "max_requests": 5, "files": files, "largest_file_bytes": largest_lines * line_bytes,
    }


def test_main_answer_cap_is_the_factor_times_the_longest_pilot_answer(tmp_path):
    upload, download, output = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a", "b", "c"])
    _download(download, [_reply("a", 120), _reply("b", 999), _reply("c", 7)])
    summary = calibrate(upload, download, output, 3, 1000, 50_000_000,
                        pilot_answer_token_cap=1000, main_answer_token_cap_factor=2)
    assert summary["pilot_longest_answer_tokens"] == 999
    assert summary["main_answer_token_cap"] == 1998
    assert json.loads(output.read_bytes()) == summary


@pytest.mark.parametrize("tokens", [1000, 1001])
def test_answer_at_the_pilot_cap_is_refused_as_possibly_cut_off(tmp_path, tokens):
    upload, download, output = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a", "b"])
    _download(download, [_reply("a", 10), _reply("b", tokens)])
    with pytest.raises(ValueError, match="pilot answer token cap"):
        calibrate(upload, download, output, 2, 1000, 50_000_000,
                  pilot_answer_token_cap=1000, main_answer_token_cap_factor=2)
    assert not output.exists()


@pytest.mark.parametrize("usage", [None, {}, {"output_tokens": None}, {"output_tokens": 0},
                                   {"output_tokens": -3}, {"output_tokens": 2.5}, {"output_tokens": "7"},
                                   {"output_tokens": True}])
def test_missing_or_invalid_answer_tokens_are_refused(tmp_path, usage):
    upload, download, output = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a"])
    row = _reply("a")
    if usage is None:
        del row["attempts"][0]["usage"]
    else:
        row["attempts"][0]["usage"] = usage
    _download(download, [row])
    with pytest.raises(ValueError, match="answer tokens"):
        calibrate(upload, download, output, 1, 1000, 50_000_000, **CAPS)
    assert not output.exists()


@pytest.mark.parametrize("await_final_wording", [False, True])
def test_answer_cap_fields_are_null_before_the_pilot_download(tmp_path, await_final_wording):
    upload, output = tmp_path / "in.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a"])
    summary = calibrate(upload, None, output, 1, 1000, 50_000_000, **CAPS,
                        await_final_wording=await_final_wording)
    assert summary["pilot_longest_answer_tokens"] is None and summary["main_answer_token_cap"] is None
    assert summary["main_requests_per_batch"] is None
    assert json.loads(output.read_bytes()) == summary


@pytest.mark.parametrize("caps", [
    {"pilot_answer_token_cap": 0, "main_answer_token_cap_factor": 2},
    {"pilot_answer_token_cap": 16384, "main_answer_token_cap_factor": 0},
])
def test_answer_cap_settings_must_be_positive(tmp_path, caps):
    upload, output = tmp_path / "in.jsonl", tmp_path / "limit.json"
    _upload(upload, ["a"])
    with pytest.raises(ValueError, match="must be positive"):
        calibrate(upload, None, output, 1, 1000, 50_000_000, **caps)
