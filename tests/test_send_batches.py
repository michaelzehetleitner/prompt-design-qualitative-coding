"""The sending command, offline: the study's answer check, its guards, the dry run, and a send through the shared
retry helper against the shared package's fake Batch API (nothing reaches a provider). The main run is tested
on invented requests in all four datasets."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys

import pytest
import study_common
from study_common.coder_stage_io import artifact, records, write_record
from study_common.llm_batch.batch import BatchesPending

from quali_coding.preregistration import collection_policy, prompt_hashes, send_batches
from quali_coding.preregistration.send_batches import MAIN_DATASETS, check_answer, dry_run, main_dry_run, \
    main_sizing, read_main_requests, read_requests, send, send_main
from quali_coding.preregistration.stage_batch_plan import measure
from quali_coding.preregistration.stage_pilot_result import calibrate
from quali_coding.providers.batch_format import BatchLines

# The fake provider lives in this repository's tests/test_llm_batch.py, copied with the study_common package.
SHARED_TESTS = Path(study_common.__file__).resolve().parents[2] / "tests"
if not (SHARED_TESTS / "test_llm_batch.py").exists():
    pytest.skip("study-common's tests (fake Batch API) are not available", allow_module_level=True)
sys.path.insert(0, str(SHARED_TESTS))
from test_llm_batch import FakeBatchAPI, response_body  # noqa: E402

CAP = 16384
# The main run's fixed sizes in these tests (Main-Answer-Token-Cap, Main-Requests-Per-Upload-File): small, so that
# seven requests fill four upload files.
MAIN_CAP, MAIN_PER_FILE = 64, 2
SETTINGS = {"model": "gpt-6-luna", "reasoning_effort": "none", "pilot_answer_token_cap": CAP, "max_retries": 2,
            "main_answer_token_cap": MAIN_CAP, "main_requests_per_upload_file": MAIN_PER_FILE,
            "repair_before_retry": True, "not_run_max_resends": 1, "delete_files_at_provider": False}


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _request(name):
    fields = _object({"reasoning": {"type": "string"},
                      "value": {"type": "string", "enum": ["Yes", "No", "not enough information"]}})
    # The fake provider answers by the first message, so each test request starts with its own.
    return {"id": f"id-{name}", "data_origin": "synthetic", "condition_id": "invented-setting",
            "messages": [{"role": "system", "content": name},
                         {"role": "user", "content": "Code this invented text: Café 🍐."}],
            "schema": _object({"zeta": fields, "alpha": fields})}


GOOD = '{"zeta":{"reasoning":"r","value":"Yes"},"alpha":{"reasoning":"r","value":"No"}}'


def _write(path, requests):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests), encoding="utf-8")


def _result(text, status="generated"):
    return {"status": status, "text": text, "provider_response_status": "stop"}


def test_a_valid_answer_is_kept_as_parsed():
    usable, value = check_answer(_request("a"), _result(GOOD), True)
    assert usable and value == {"response": json.loads(GOOD), "repair": None}


def test_a_repairable_answer_is_repaired_before_any_retry():
    usable, value = check_answer(_request("a"), _result("```json\n" + GOOD + "\n```"), True)
    assert usable and value["repair"]["operations"] == ["removed_json_fence"]
    assert value["response"]["alpha"]["value"] == "No"
    assert check_answer(_request("a"), _result("```json\n" + GOOD + "\n```"), False)[0] is False


@pytest.mark.parametrize(("result", "reason"), [
    (_result("not json"), ""),
    (_result('{"zeta":{"reasoning":"r","value":"Maybe"},"alpha":{"reasoning":"r","value":"No"}}'), "value"),
    (_result(GOOD, status="incomplete"), "provider answer status"),
    (_result(None, status="refused"), "provider answer status"),
])
def test_unusable_answers_give_a_reason(result, reason):
    usable, detail = check_answer(_request("a"), result, True)
    assert usable is False and isinstance(detail, str) and reason in detail


@pytest.mark.parametrize("origin", ["real", None])
def test_only_invented_requests_are_read(tmp_path, origin):
    request = _request("a")
    request["data_origin"] = origin
    _write(tmp_path / "pilot.jsonl", [_request("b"), request])
    with pytest.raises(ValueError, match=r"invented data.*release gate \(Preregistration-Published\)"):
        read_requests(tmp_path / "pilot.jsonl")


def test_two_requests_with_the_same_messages_are_refused(tmp_path):
    twin = {**_request("a"), "id": "id-twin"}
    _write(tmp_path / "pilot.jsonl", [_request("a"), twin])
    with pytest.raises(ValueError, match="repeats the messages"):
        read_requests(tmp_path / "pilot.jsonl")


def test_a_request_the_provider_does_not_run_gets_two_batch_attempts_in_total():
    # The settings file R and Python share: one resend after the first batch attempt.
    assert send_batches.study_settings()["not_run_max_resends"] == 1


def test_dry_run_counts_bytes_and_the_most_it_can_cost():
    plan = dry_run([_request("a"), _request("b")], SETTINGS, CAP)
    assert plan["requests"] == 2 and plan["endpoint"] == "/v1/chat/completions"
    assert plan["answer_token_cap"] == CAP and plan["upload_bytes"] > plan["largest_request_bytes"] > 0
    assert plan["most_cost_usd_with_all_retries"] == pytest.approx(3 * plan["most_cost_usd_first_round"])


def test_without_send_nothing_is_sent_and_no_cost_record_is_made(tmp_path, capsys, monkeypatch):
    requests, ledger = tmp_path / "pilot.jsonl", tmp_path / "ledger.sqlite"
    _write(requests, [_request("a")])
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    monkeypatch.setattr(send_batches, "send", lambda *a, **k: pytest.fail("sent without --send"))
    send_batches.main(["pilot", "--requests", str(requests), "--ledger", str(ledger),
                       "--output", str(tmp_path / "results.jsonl")])
    assert "nothing was sent" in capsys.readouterr().out
    assert not ledger.exists() and not (tmp_path / "results.jsonl").exists()


def test_send_needs_a_spending_limit(tmp_path, monkeypatch):
    requests = tmp_path / "pilot.jsonl"
    _write(requests, [_request("a")])
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    with pytest.raises(SystemExit):
        send_batches.main(["pilot", "--requests", str(requests), "--send"])


def test_send_retries_unusable_answers_keeps_every_attempt_and_feeds_the_calibration(tmp_path):
    from study_common.llm.ledger import BudgetLedger
    from quali_coding.providers.batch_format import study_client

    fake = FakeBatchAPI()
    texts = {"fine": [GOOD], "fenced": ["```json\n" + GOOD + "\n```"], "late": ["no", GOOD],
             "never": ["no", "{}", "still no"]}
    fake.answer = lambda prompt: texts[prompt][min(fake.attempts[prompt], len(texts[prompt])) - 1]
    requests = [_request(name) for name in texts]
    metered = study_client(BudgetLedger(tmp_path / "ledger.sqlite", "1.00"), "gpt-6-luna", "none", CAP)
    metered.client = fake
    output = tmp_path / "results.jsonl"
    summary = send(requests, SETTINGS, CAP, stage="pilot", ledger_path=None, limit_usd=None, output=output,
                   metered=metered, batch_options={"poll_initial_seconds": 0, "poll_max_seconds": 0,
                                                   "sleep": lambda seconds: None})
    assert summary == {"answers": {"usable": 3, "unusable": 1, "provider_failure": 0}, "rounds": 3}
    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert [r["id"] for r in records] == [r["id"] for r in requests]
    fine, fenced, late, never = records
    assert fine["status"] == "usable" and fine["response"] == json.loads(GOOD) and len(fine["attempts"]) == 1
    assert fenced["repair"]["operations"] == ["removed_json_fence"] and len(fenced["attempts"]) == 1
    assert [a["failure"] is None for a in late["attempts"]] == [False, True]
    assert never["status"] == "unusable" and never["response"] is None and len(never["attempts"]) == 3
    first = fine["attempts"][0]
    assert first["returned_model"] == "gpt-6-luna" and first["usage"]["output_tokens"] == 2
    assert first["result_line_bytes"] > 0
    # Every request the provider saw is the shared Chat Completions request with the strict schema.
    bodies = [line["body"] for upload in fake.uploads for line in upload["lines"]]
    assert {body["response_format"]["json_schema"]["strict"] for body in bodies} == {True}
    assert {body["max_completion_tokens"] for body in bodies} == {CAP}

    pilot = tmp_path / "pilot.jsonl"
    _write(pilot, requests)
    calibration = calibrate(pilot, output, tmp_path / "calibration.json", 4, 1000, 50_000_000,
                            pilot_answer_token_cap=CAP, main_answer_token_cap_factor=2)
    assert calibration["pilot_longest_answer_tokens"] == 2 and calibration["main_answer_token_cap"] == 4
    assert calibration["pilot_result_bytes"] == sum(r["attempts"][0]["result_line_bytes"] for r in records)


def test_paid_test_sends_only_the_first_requests_with_its_own_files(tmp_path, monkeypatch):
    requests = tmp_path / "pilot.jsonl"
    _write(requests, [_request(name) for name in "abc"])
    calls = []
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    monkeypatch.setattr(send_batches, "send", lambda sent, *a, **k: calls.append((sent, k)) or {})
    send_batches.main(["test", "--first", "2", "--requests", str(requests), "--send", "--limit-usd", "5"])
    (sent, options), = calls
    assert [r["id"] for r in sent] == ["id-a", "id-b"] and options["stage"] == "test"
    assert (options["ledger_path"], options["output"]) == (send_batches.TEST_LEDGER, send_batches.TEST_RESULTS)
    assert send_batches.TEST_LEDGER != send_batches.PILOT_LEDGER


@pytest.mark.parametrize("arguments", [["test"], ["test", "--first", "0"], ["pilot", "--first", "2"]])
def test_first_belongs_to_the_paid_test_only(tmp_path, monkeypatch, arguments):
    requests = tmp_path / "pilot.jsonl"
    _write(requests, [_request("a")])
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    with pytest.raises(SystemExit):
        send_batches.main(arguments + ["--requests", str(requests)])


def test_the_dry_run_names_where_the_key_would_come_from_without_showing_it(tmp_path, monkeypatch):
    from study_common.llm.credentials import DATA_ENV

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv(DATA_ENV, str(tmp_path))
    key_file = tmp_path / "credentials" / "openai.env"
    assert send_batches.key_source(key_file).startswith("none found")
    key_file.parent.mkdir()
    key_file.write_text("OPENAI_API_KEY=invented-file-key\n", encoding="utf-8")
    assert send_batches.key_source(key_file) == f"file {key_file}"
    monkeypatch.setenv("OPENAI_API_KEY", "invented-environment-key")
    assert "invented" not in send_batches.key_source(key_file)


# --- the main run ----------------------------------------------------------------------------------------------

UPLOAD_LIMIT = 10_000_000
GATE_ON = "https://osf.io/abcde 2026-01-15"
GATE = {"address": "https://osf.io/abcde", "date": "2026-01-15"}
FAST = {"poll_initial_seconds": 0, "poll_max_seconds": 0, "sleep": lambda seconds: None}
# Seven invented requests in the four datasets, in the pipeline's order; the first round fills four upload files.
MAIN_NAMES = {"goemotions": ["fine", "late", "fenced"], "civic": ["fine", "lost"], "persuasion": ["fine"],
              "quali_trends": ["never"]}
MAIN_TEXTS = {"late": ["no", GOOD], "fenced": ["```json\n" + GOOD + "\n```"], "never": ["no", "{}", "still no"]}
RECORD_FIELDS = {"id", "dataset", "data_origin", "condition_id", "endpoint", "model", "reasoning_effort",
                 "answer_token_cap", "status", "response", "repair", "attempts"}
ATTEMPT_FIELDS = {"round", "label", "provider_failure", "provider_resends", "status", "finish_reason",
                  "returned_model", "usage", "text", "result_line_bytes", "failure", "repair", "via"}


def _main_request(dataset, name, origin="synthetic"):
    return {**_request(f"{dataset}-{name}"), "data_origin": origin}


def _prompt_file(path, requests):
    with artifact(path) as stream:
        for request in requests:
            write_record(stream, request)


def _layout(folder, dataset, upload_limit=UPLOAD_LIMIT, cap=MAIN_CAP, per_file=MAIN_PER_FILE):
    """The dataset's batch layout, made by the pipeline's own stage with the main run's sizes."""
    measure(folder / dataset / "requests.jsonl.gz", folder / dataset / "batch-layout.json", "gpt-6-luna", "none", [],
            upload_limit, answer_token_cap=cap, requests_per_upload_file=per_file)


def _main_files(folder, origin="synthetic", names=None, **layout):
    """Prompt files and batch layouts of the four datasets in ``folder``."""
    for dataset in MAIN_DATASETS:
        _prompt_file(folder / dataset / "requests.jsonl.gz",
                     [_main_request(dataset, name, origin) for name in (names or MAIN_NAMES)[dataset]])
        _layout(folder, dataset, **layout)


def _fake_main(**options):
    fake = FakeBatchAPI(**options)

    def answer(prompt):
        texts = MAIN_TEXTS.get(prompt.split("-", 1)[1], [GOOD])
        return texts[min(fake.attempts[prompt], len(texts)) - 1]
    fake.answer = answer
    return fake


def _metered(ledger, fake):
    """A new cost record object on ``ledger`` (as a new process would open it) that talks to the fake provider."""
    from study_common.llm.ledger import BudgetLedger
    from quali_coding.providers.batch_format import study_client

    metered = study_client(BudgetLedger(ledger, "1.00"), "gpt-6-luna", "none", MAIN_CAP)
    metered.client = fake
    return metered


def _send_main(folder, by_dataset, sizing, fake, **options):
    return send_main(by_dataset, SETTINGS, sizing, ledger_path=None, limit_usd=None, results_folder=folder / "main",
                     metered=_metered(folder / "main" / "ledger.sqlite", fake), batch_options=FAST, **options)


def _results(folder):
    return {dataset: [json.loads(line) for line in (folder / "main" / f"{dataset}-results.jsonl")
                      .read_text(encoding="utf-8").splitlines()] for dataset in MAIN_DATASETS}


def _stops(capsys, arguments, reason):
    """The command stops on an expected refusal: one line on stderr naming ``reason``, exit status 1, no traceback."""
    with pytest.raises(SystemExit) as stop:
        send_batches.main(arguments)
    err = capsys.readouterr().err
    assert stop.value.code == 1 and err.startswith("Stopped: ") and err.count("\n") == 1 and reason in err
    assert "Traceback" not in err
    return err


@pytest.fixture
def policy(tmp_path, monkeypatch):
    """A settings file with the given origin and release gate, read by the real gate readers."""
    def write(origin="synthetic", gate=""):
        path = tmp_path / "collection_policy.dcf"
        path.write_text(f"Preregistration-Published: {gate}\nData-Origin: {origin}\n", encoding="utf-8")
        monkeypatch.setattr(collection_policy, "POLICY_FILE", path)
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    monkeypatch.setattr(send_batches, "key_source", lambda path: "not looked up in tests")
    return write


@pytest.fixture
def registered(tmp_path, monkeypatch):
    """The check of a run on real data reads this registered-prompts file instead of the repository's. Written as
    prompt_hashes.py writes it: from the request files in ``folder``, or the given ``rows``; returns the rows."""
    path = tmp_path / "prompt_hashes.csv"
    monkeypatch.setattr(send_batches, "PROMPT_FREEZE_FILE", path)

    def write(folder=None, rows=None):
        if rows is None:
            rows = []
            for dataset in MAIN_DATASETS:
                count, digest = prompt_hashes.freeze_value(
                    request["id"] for request in records(folder / dataset / "requests.jsonl.gz"))
                rows.append({"dataset": dataset, "requests": count, "sha256": digest})
        with path.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=prompt_hashes.FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return rows
    return write


def test_main_sends_all_datasets_in_one_cost_record_and_writes_results_per_dataset(tmp_path):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    by_dataset = read_main_requests(folder, "synthetic", None)
    sizing = main_sizing(folder, by_dataset, SETTINGS)
    assert sizing == {"answer_token_cap": MAIN_CAP, "max_requests_per_file": 2, "max_bytes_per_file": UPLOAD_LIMIT}
    plan = main_dry_run(by_dataset, SETTINGS, sizing)
    fake = _fake_main()
    fake.expire = {"civic-lost": 2}  # not run in either of its two batch attempts
    summary = _send_main(folder, by_dataset, sizing, fake)

    # The dry run predicts the first round exactly: four upload files of at most two requests, and their bytes.
    assert [len(upload["lines"]) for upload in fake.uploads[:4]] == [2, 2, 2, 1]
    assert plan["total"]["upload_files"] == 4 and plan["total"]["requests"] == 7
    assert plan["total"]["upload_bytes"] == sum(upload["bytes"] for upload in fake.uploads[:4])
    assert {d: plan["datasets"][d]["upload_files_with_its_requests"] for d in MAIN_DATASETS} == {
        "goemotions": 2, "civic": 2, "persuasion": 1, "quali_trends": 1}
    assert [plan["datasets"][d]["requests"] for d in MAIN_DATASETS] == [3, 2, 1, 1]
    assert sum(plan["datasets"][d]["upload_bytes"] for d in MAIN_DATASETS) == plan["total"]["upload_bytes"]
    assert plan["total"]["most_cost_usd_with_all_retries"] == pytest.approx(
        3 * plan["total"]["most_cost_usd_first_round"])

    assert (summary["requests_per_upload_file"], summary["bytes_per_upload_file"]) == (2, UPLOAD_LIMIT)
    assert summary["rounds"] == 3
    assert {d: summary["datasets"][d]["answers"] for d in MAIN_DATASETS} == {
        "goemotions": {"usable": 3, "unusable": 0, "provider_failure": 0},
        "civic": {"usable": 1, "unusable": 0, "provider_failure": 1},
        "persuasion": {"usable": 1, "unusable": 0, "provider_failure": 0},
        "quali_trends": {"usable": 0, "unusable": 1, "provider_failure": 0}}
    bodies = [line["body"] for upload in fake.uploads for line in upload["lines"]]
    assert {body["max_completion_tokens"] for body in bodies} == {MAIN_CAP}

    # One results file per dataset, in prompt order, in the pilot's record format plus the dataset.
    results = _results(folder)
    for dataset in MAIN_DATASETS:
        assert [r["id"] for r in results[dataset]] == [r["id"] for r in by_dataset[dataset]]
        assert all(set(r) == RECORD_FIELDS and r["dataset"] == dataset and r["answer_token_cap"] == MAIN_CAP
                   for r in results[dataset])
        assert all(set(a) == ATTEMPT_FIELDS and a["via"] == "batch" for r in results[dataset] for a in r["attempts"])
    fine, late, fenced = results["goemotions"]
    assert fine["status"] == "usable" and fine["response"] == json.loads(GOOD) and len(fine["attempts"]) == 1
    assert late["status"] == "usable" and [a["failure"] is None for a in late["attempts"]] == [False, True]
    assert fenced["repair"]["operations"] == ["removed_json_fence"]
    (never,) = results["quali_trends"]
    assert never["status"] == "unusable" and len(never["attempts"]) == 3
    lost = results["civic"][1]
    assert lost["status"] == "provider_failure" and lost["response"] is None and len(lost["attempts"]) == 1
    assert lost["attempts"][0]["provider_resends"] == 1 and "batch_expired" in lost["attempts"][0]["provider_failure"]

    # The request the provider did not run is listed, with what sending it alone would cost at the normal price.
    not_run = summary["not_run"]
    assert not_run["total"]["count"] == 1 and "without the Batch API" in not_run["price"]["kind"]
    civic = not_run["datasets"]["civic"]
    assert civic["requests"] == [{"id": "id-civic-lost", "reason": lost["attempts"][0]["provider_failure"],
                                  "sent_without_batch": False}]
    batch_bound = BatchLines("gpt-6-luna", "none", MAIN_CAP).reservation_nanodollars(by_dataset["civic"][1])
    assert civic["most_cost_usd_one_attempt_each"] == pytest.approx(2 * batch_bound / 1e9, abs=2e-9)
    assert civic["most_cost_usd_with_all_retries"] == pytest.approx(3 * civic["most_cost_usd_one_attempt_each"])
    # civic's one answered request: 100 input and 2 answer tokens at $0.10 and $0.50 per million.
    assert civic["likely_from"] == {"scope": "dataset", "answered_requests": 1, "average_usd_per_request": 1.1e-05}
    assert civic["likely_cost_usd"] == pytest.approx(1.1e-05)
    assert not_run["total"]["likely_cost_usd"] == pytest.approx(1.1e-05)
    assert all(not_run["datasets"][d]["count"] == 0 and not_run["datasets"][d]["likely_cost_usd"] == 0.0
               for d in ("goemotions", "persuasion", "quali_trends"))

    # Running again on the same cost record sends nothing and writes the same results.
    created = len(fake.created)
    before = {d: (folder / "main" / f"{d}-results.jsonl").read_bytes() for d in MAIN_DATASETS}
    assert _send_main(folder, by_dataset, sizing, fake) == summary and len(fake.created) == created
    assert {d: (folder / "main" / f"{d}-results.jsonl").read_bytes() for d in MAIN_DATASETS} == before


def test_main_run_again_collects_open_batches_and_sends_nothing_twice(tmp_path):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    by_dataset = read_main_requests(folder, "synthetic", None)
    sizing = main_sizing(folder, by_dataset, SETTINGS)
    fake = _fake_main(polls_until_done=2)
    with pytest.raises(BatchesPending):
        _send_main(folder, by_dataset, sizing, fake, wait_seconds=0)
    assert len(fake.created) == 4 and not list((folder / "main").glob("*-results.jsonl"))
    summary = _send_main(folder, by_dataset, sizing, fake)
    # The four open batches were collected, not sent again; only the answer retries went out after them.
    sent = Counter(line["body"]["messages"][0]["content"] for upload in fake.uploads for line in upload["lines"])
    assert sent == {"goemotions-fine": 1, "goemotions-late": 2, "goemotions-fenced": 1, "civic-fine": 1,
                    "civic-lost": 1, "persuasion-fine": 1, "quali_trends-never": 3}
    assert summary["datasets"]["civic"]["answers"] == {"usable": 2, "unusable": 0, "provider_failure": 0}
    assert summary["not_run"]["total"]["count"] == 0
    assert [r["id"] for r in _results(folder)["goemotions"]] == [r["id"] for r in by_dataset["goemotions"]]


def test_main_refuses_real_requests_while_the_gate_is_off(tmp_path, policy, capsys):
    folder = tmp_path / "real"
    _main_files(folder, origin="real")
    with pytest.raises(ValueError, match="release gate is off: Preregistration-Published is empty"):
        read_main_requests(folder, "synthetic", None)
    arguments = ["main", "--folder", str(folder)]
    for origin in ("synthetic", "real"):  # Data-Origin cannot be real while the gate is off either
        policy(origin=origin)
        _stops(capsys, arguments, "Preregistration-Published")
    assert not (folder / "main").exists()


def test_main_takes_real_requests_with_the_gate_on_and_data_origin_real(tmp_path, policy, registered, capsys):
    folder = tmp_path / "real"
    _main_files(folder, origin="real")
    registered(folder)
    policy(origin="real", gate=GATE_ON)
    send_batches.main(["main", "--folder", str(folder)])
    out = capsys.readouterr().out
    plan = json.JSONDecoder().raw_decode(out)[0]
    assert plan["data_origin"] == "real" and plan["release_gate"] == GATE
    assert plan["total"]["requests"] == 7 and "nothing was sent" in out and not (folder / "main").exists()


@pytest.mark.parametrize(("marked", "origin", "gate"), [("synthetic", "real", GATE), ("real", "synthetic", GATE),
                                                        (None, "synthetic", None)])
def test_main_refuses_requests_whose_origin_differs_from_the_setting(tmp_path, marked, origin, gate):
    folder = tmp_path / "prompts"
    _main_files(folder, origin=marked)
    with pytest.raises(ValueError, match=f"but Data-Origin is {origin}"):
        read_main_requests(folder, origin, gate)


def test_main_refuses_the_same_messages_in_two_datasets(tmp_path):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    _prompt_file(folder / "civic" / "requests.jsonl.gz", [{**_main_request("goemotions", "fine"), "id": "id-twin"}])
    with pytest.raises(ValueError, match="id-twin repeats the messages"):
        read_main_requests(folder, "synthetic", None)


def test_main_sizes_come_from_the_two_settings_and_no_pilot_file(tmp_path):
    # The study's settings file holds the main run's fixed sizes, and the sending
    # command reads them from there.
    assert collection_policy.integer_setting("Main-Answer-Token-Cap") == 16384
    assert collection_policy.integer_setting("Main-Requests-Per-Upload-File") == 1000
    settings = send_batches.study_settings()
    assert (settings["main_answer_token_cap"], settings["main_requests_per_upload_file"]) == (16384, 1000)
    # Other settings give other sizes; no sizing file of a pilot is read (none exists here).
    other = {**SETTINGS, "main_answer_token_cap": 128, "main_requests_per_upload_file": 3}
    folder = tmp_path / "synthetic"
    _main_files(folder, cap=128, per_file=3)
    by_dataset = read_main_requests(folder, "synthetic", None)
    sizing = main_sizing(folder, by_dataset, other)
    assert sizing == {"answer_token_cap": 128, "max_requests_per_file": 3, "max_bytes_per_file": UPLOAD_LIMIT}
    assert main_dry_run(by_dataset, other, sizing)["total"]["upload_files"] == 3
    assert not list(tmp_path.rglob("batch-calibration.json"))
    with pytest.raises(ValueError, match="must be a positive whole number"):
        main_sizing(folder, by_dataset, {**other, "main_requests_per_upload_file": 0})


def test_main_refuses_batch_layouts_that_disagree(tmp_path):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    by_dataset = read_main_requests(folder, "synthetic", None)
    _layout(folder, "civic", upload_limit=UPLOAD_LIMIT // 2)
    with pytest.raises(ValueError, match="disagree on the bytes per upload file"):
        main_sizing(folder, by_dataset, SETTINGS)
    _layout(folder, "civic", per_file=3)
    with pytest.raises(ValueError, match="civic has requests_per_upload_file 3; the main run sends 2"):
        main_sizing(folder, by_dataset, SETTINGS)
    _layout(folder, "civic", cap=CAP)
    with pytest.raises(ValueError, match="civic has answer_token_cap 16384; the main run sends 64"):
        main_sizing(folder, by_dataset, SETTINGS)
    _layout(folder, "civic")
    assert main_sizing(folder, by_dataset, SETTINGS)["max_bytes_per_file"] == UPLOAD_LIMIT
    with pytest.raises(ValueError, match="model 'gpt-6-luna'; the main run sends 'gpt-6.1-sol'"):
        main_sizing(folder, by_dataset, {**SETTINGS, "model": "gpt-6.1-sol"})
    # A prompt file changed after its layout was made.
    _prompt_file(folder / "civic" / "requests.jsonl.gz", by_dataset["civic"] + [_main_request("civic", "extra")])
    with pytest.raises(ValueError, match="civic counts 2 requests; its prompt file holds 3"):
        main_sizing(folder, read_main_requests(folder, "synthetic", None), SETTINGS)
    (folder / "persuasion" / "batch-layout.json").unlink()
    with pytest.raises(ValueError, match="No batch layout of persuasion"):
        main_sizing(folder, by_dataset, SETTINGS)


def test_main_dry_run_sends_nothing_and_a_send_uses_the_main_files(tmp_path, policy, monkeypatch, capsys):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    policy()
    calls = []
    monkeypatch.setattr(send_batches, "send_main",
                        lambda *a, **k: calls.append(k) or {"not_run": {"total": {"count": 0}}})
    arguments = ["main", "--folder", str(folder)]
    send_batches.main(arguments)
    out = capsys.readouterr().out
    plan = json.JSONDecoder().raw_decode(out)[0]
    assert plan["total"]["upload_files"] == 4 and plan["requests_per_upload_file"] == 2
    assert plan["bytes_per_upload_file"] == UPLOAD_LIMIT and plan["answer_token_cap"] == MAIN_CAP
    assert "nothing was sent" in out and calls == [] and not (folder / "main").exists()
    with pytest.raises(SystemExit):
        send_batches.main(arguments + ["--send"])  # no spending limit
    send_batches.main(arguments + ["--send", "--limit-usd", "5"])
    (options,) = calls
    assert options["ledger_path"] == folder / "main" / "ledger.sqlite" and options["limit_usd"] == "5"
    assert options["results_folder"] == folder / "main"


@pytest.mark.parametrize("arguments", [["main", "--first", "2"], ["main", "--requests", "pilot.jsonl"],
                                       ["main", "--output", "results.jsonl"], ["pilot", "--folder", "data"],
                                       ["test", "--first", "1", "--folder", "data"],
                                       ["main", "--calibration", "sizing.json"],
                                       ["pilot", "--direct"], ["main", "--direct", "--ledger", "other.sqlite"],
                                       ["main", "--direct", "--wait-seconds", "5"]])
def test_main_and_pilot_options_stay_apart(monkeypatch, arguments):
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    with pytest.raises(SystemExit):
        send_batches.main(arguments)


# --- the dry run's sizes per dataset, without any pilot --------------------------------------------------------

def test_main_dry_run_shows_each_dataset_with_the_fixed_sizes(tmp_path, policy, monkeypatch, capsys):
    folder = tmp_path / "synthetic"
    by_dataset = {dataset: [_main_request(dataset, name) for name in MAIN_NAMES[dataset]] for dataset in MAIN_DATASETS}
    lines = BatchLines("gpt-6-luna", "none", MAIN_CAP)  # the main run's cap
    sizes = {d: [len(lines.line(r)) for r in by_dataset[d]] for d in MAIN_DATASETS}
    # An upload file holds one request: the bytes alone need seven files.
    _main_files(folder, upload_limit=max(max(s) for s in sizes.values()))
    policy()
    monkeypatch.setattr(send_batches, "send_main", lambda *a, **k: pytest.fail("sent in a dry run"))
    send_batches.main(["main", "--folder", str(folder)])
    out = capsys.readouterr().out
    plan = json.JSONDecoder().raw_decode(out)[0]
    assert "preliminary" not in plan and "sizing_file" not in plan and "nothing was sent" in out
    assert plan["answer_token_cap"] == MAIN_CAP and plan["requests_per_upload_file"] == MAIN_PER_FILE
    assert plan["total"]["upload_files"] == 7
    for dataset in MAIN_DATASETS:
        part = plan["datasets"][dataset]
        first_round = sum(lines.reservation_nanodollars(r) for r in by_dataset[dataset]) / 1e9
        assert part["requests"] == len(by_dataset[dataset]) and part["upload_bytes"] == sum(sizes[dataset])
        assert part["largest_request_bytes"] == max(sizes[dataset])
        assert part["upload_files_with_its_requests"] == len(by_dataset[dataset])
        assert part["most_cost_usd_first_round"] == pytest.approx(first_round)
        assert part["most_cost_usd_with_all_retries"] == pytest.approx(3 * first_round)
    assert plan["total"]["requests"] == 7
    assert plan["total"]["most_cost_usd_with_all_retries"] == pytest.approx(
        3 * plan["total"]["most_cost_usd_first_round"])
    assert not (folder / "main").exists()


def test_the_main_command_checks_layouts_and_origins(tmp_path, policy, capsys):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    arguments = ["main", "--folder", str(folder)]
    policy()
    _layout(folder, "civic", per_file=3)  # made for other requests per upload file
    _stops(capsys, arguments, "civic")
    _layout(folder, "civic", upload_limit=UPLOAD_LIMIT // 2)
    _stops(capsys, arguments, "disagree on the bytes per upload file")
    _layout(folder, "civic")
    _prompt_file(folder / "civic" / "requests.jsonl.gz", [_main_request("civic", "fine", "real")])
    _stops(capsys, arguments, "release gate is off")
    policy(origin="real", gate=GATE_ON)
    _stops(capsys, arguments, "marked as 'synthetic' data, but Data-Origin is real")


# --- a run on real data sends only the registered prompts ------------------------------------------------------

DIFFER = "request files of civic differ from the registered prompts"


def test_real_requests_must_match_the_registered_prompts(tmp_path, policy, registered, capsys):
    folder = tmp_path / "real"
    _main_files(folder, origin="real")
    rows = registered(folder)
    policy(origin="real", gate=GATE_ON)
    arguments = ["main", "--folder", str(folder)]
    send_batches.main(arguments)
    assert "nothing was sent" in capsys.readouterr().out
    civic = folder / "civic" / "requests.jsonl.gz"
    kept = list(records(civic))
    changed = [{**kept[0], "id": kept[0]["id"] + "-changed"}] + kept[1:]
    added = kept + [_main_request("civic", "extra", "real")]
    for requests in (changed, kept[:1], added):  # one id changed, one request removed, one added
        _prompt_file(civic, requests)
        _layout(folder, "civic")  # the layout agrees with the file: only the registered value differs
        _stops(capsys, arguments, DIFFER)
    _prompt_file(civic, kept)
    _layout(folder, "civic")
    others = [row for row in rows if row["dataset"] != "civic"]
    for broken, found in ((others, "found 0"), (rows + [rows[1]], "found 2")):  # no row, two rows for civic
        registered(rows=broken)
        assert DIFFER in _stops(capsys, arguments, found)
    registered(rows=rows)
    send_batches.main(arguments)
    assert not (folder / "main").exists()


def test_the_check_comes_before_any_call_to_the_provider(tmp_path, policy, registered, monkeypatch, capsys):
    folder = tmp_path / "real"
    names = {"goemotions": ["fine", "lost"], "civic": ["fine"], "persuasion": ["fine"], "quali_trends": ["fine"]}
    _batch_with_not_run(folder, names=names, not_run=("goemotions-lost",), origin="real", gate=GATE)
    rows = registered(folder)
    registered(rows=[{**row, "requests": row["requests"] + 1} if row["dataset"] == "civic" else row for row in rows])
    direct = FakeDirect({"goemotions-lost": [GOOD]})
    _offline(monkeypatch, direct)
    monkeypatch.setattr(send_batches, "send_main", lambda *a, **k: pytest.fail("sent unregistered prompts"))
    policy(origin="real", gate=GATE_ON)
    arguments = ["main", "--folder", str(folder)]
    for options in ([], ["--send", "--limit-usd", "0.50"], ["--direct"], ["--direct", "--send", "--limit-usd", "0.50"]):
        _stops(capsys, arguments + options, DIFFER)
    assert direct.calls == {} and not (folder / "main" / "direct-ledger.sqlite").exists()


def test_invented_requests_are_not_checked_against_the_registered_prompts(tmp_path, policy, registered, capsys):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    registered(rows=[])  # would match no dataset
    for gate in ("", GATE_ON):
        policy(gate=gate)
        send_batches.main(["main", "--folder", str(folder)])
        assert "nothing was sent" in capsys.readouterr().out


def test_expected_stops_print_one_line_and_bugs_still_show_a_traceback(tmp_path, monkeypatch, capsys):
    _write(tmp_path / "pilot.jsonl", [{**_request("a"), "data_origin": "real"}])
    monkeypatch.setattr(send_batches, "study_settings", lambda: SETTINGS)
    _stops(capsys, ["pilot", "--requests", str(tmp_path / "pilot.jsonl")], "not marked as invented data")

    def bug(path):
        raise KeyError("a bug")
    monkeypatch.setattr(send_batches, "read_requests", bug)
    with pytest.raises(KeyError):
        send_batches.main(["pilot", "--requests", str(tmp_path / "pilot.jsonl")])


# --- requests the provider did not run, sent without the Batch API ----------------------------------------------

class FakeServerError(Exception):
    """A failed call as the provider's SDK raises it: HTTP 500, the outcome unknown."""
    status_code = 500
    code = "server_error"


class FakeDirect:
    """A stand-in for the provider's synchronous Chat Completions, the shared client's ``client``: it answers by
    the request's first message, the next of its ``texts`` per call; ``errors`` maps a prompt to what its calls
    raise. Nothing reaches a provider."""

    def __init__(self, texts, errors=None):
        self.texts, self.errors, self.calls, self.bodies = texts, errors or {}, Counter(), []
        self.chat = type("Chat", (), {"completions": type("Completions", (), {"create": self.create})()})()

    def create(self, **request):
        prompt = request["messages"][0]["content"]
        self.calls[prompt] += 1
        self.bodies.append(request)
        if prompt in self.errors:
            raise self.errors[prompt]
        texts = self.texts[prompt]
        return response_body(texts[min(self.calls[prompt], len(texts)) - 1])


def _offline(monkeypatch, direct):
    """Every shared client the command makes talks to the stand-in ``direct`` instead of the provider."""
    made = send_batches.study_client

    def offline(*args, **kwargs):
        client = made(*args, **kwargs)
        client.client = direct
        return client
    monkeypatch.setattr(send_batches, "study_client", offline)


def _direct_metered(folder, direct, limit="0.50"):
    """The direct run's own cost record (its own spending limit), talking to the stand-in."""
    from study_common.llm.ledger import BudgetLedger
    from quali_coding.providers.batch_format import study_client

    metered = study_client(BudgetLedger(folder / "main" / "direct-ledger.sqlite", limit), "gpt-6-luna", "none",
                           MAIN_CAP)
    metered.client = direct
    return metered


def _send_direct(folder, by_dataset, sizing, direct, limit="0.50"):
    return send_batches.send_direct(by_dataset, SETTINGS, sizing, results_folder=folder / "main", limit_usd=limit,
                                    metered=_direct_metered(folder, direct, limit))


def _bytes(folder):
    return {d: (folder / "main" / f"{d}-results.jsonl").read_bytes() for d in MAIN_DATASETS}


def _ledger(path):
    """The snapshot of a cost record, opened with the limit it holds."""
    return send_batches._existing_ledger(path).snapshot()


# Requests the provider does not run in either of their batch attempts: lost (then answered without batch),
# fenced (repaired), retried (unusable, then usable, both without batch) and late-lost (unusable in batch round 0,
# its answer retry not run: it continues without batch from round 1).
DIRECT_NAMES = {"goemotions": ["fine", "lost"], "civic": ["fenced", "retried"], "persuasion": ["fine", "late-lost"],
                "quali_trends": ["fine"]}
DIRECT_TEXTS = {"goemotions-lost": [GOOD], "civic-fenced": ["```json\n" + GOOD + "\n```"],
                "civic-retried": ["no", GOOD], "persuasion-late-lost": [GOOD]}


def _batch_with_not_run(folder, names=DIRECT_NAMES, not_run=("goemotions-lost", "civic-fenced", "civic-retried"),
                        origin="synthetic", gate=None):
    """The main run on invented requests, some not run in either batch attempt; returns its pieces."""
    _main_files(folder, origin=origin, names=names)
    by_dataset = read_main_requests(folder, origin, gate)
    sizing = main_sizing(folder, by_dataset, SETTINGS)
    fake = _fake_main()
    fake.expire = {prompt: 2 for prompt in not_run}
    answer = fake.answer

    def answer_late_lost(prompt):
        if prompt == "persuasion-late-lost":
            fake.expire[prompt] = fake.attempts[prompt] + 2  # its answer retry is not run in either batch attempt
            return "no"
        return answer(prompt)
    fake.answer = answer_late_lost
    summary = _send_main(folder, by_dataset, sizing, fake)
    return by_dataset, sizing, fake, summary


def test_requests_not_run_in_batch_are_listed_then_sent_without_batch_and_merged(tmp_path, policy, monkeypatch,
                                                                                capsys):
    folder = tmp_path / "synthetic"
    by_dataset, sizing, fake, summary = _batch_with_not_run(folder)
    assert summary["not_run"]["total"]["count"] == 4
    arguments = ["main", "--folder", str(folder)]
    policy()

    # The end of the batch run says how to continue: the direct dry run first, then the direct send.
    monkeypatch.setattr(send_batches, "send_main", lambda *a, **k: summary)
    send_batches.main(arguments + ["--send", "--limit-usd", "1.00"])
    out = capsys.readouterr().out
    assert "4 requests are recorded as not run" in out and "2 batch attempts each" in out
    assert f"main --direct --folder {folder} (the list and the estimate)" in out
    assert f"main --direct --folder {folder} --send --limit-usd <amount>" in out

    # The direct dry run lists them with the estimate of the batch run's not-run list; it sends and writes nothing.
    before = _bytes(folder)
    direct = FakeDirect(DIRECT_TEXTS)
    _offline(monkeypatch, direct)
    send_batches.main(arguments + ["--direct"])
    out = capsys.readouterr().out
    plan = json.JSONDecoder().raw_decode(out)[0]
    assert plan["to_send"] == summary["not_run"] and plan["cost_record_exists"] is False
    assert [r["id"] for r in plan["to_send"]["datasets"]["civic"]["requests"]] == ["id-civic-fenced",
                                                                                   "id-civic-retried"]
    assert plan["to_send"]["datasets"]["goemotions"]["most_cost_usd_one_attempt_each"] > 0
    assert plan["to_send"]["datasets"]["goemotions"]["likely_cost_usd"] == pytest.approx(1.1e-05)
    assert plan["already_sent_without_batch"] == {d: [] for d in MAIN_DATASETS} and "Dry run: nothing" in out
    assert direct.calls == {} and _bytes(folder) == before
    assert not (folder / "main" / "direct-ledger.sqlite").exists()

    # The direct send: one request at a time, the study's answer rule, its own cost record.
    sent = _send_direct(folder, by_dataset, sizing, direct)
    assert sent["stopped"] is None and sent["calls_sent_now"] == 5
    assert direct.calls == {"goemotions-lost": 1, "civic-fenced": 1, "civic-retried": 2, "persuasion-late-lost": 1}
    assert sent["datasets"]["civic"]["without_batch"] == {"usable": 2, "unusable": 0, "provider_failure": 0,
                                                          "still_to_send": 0}
    # The identical request body the batch line carried: model, effort, main-run cap, strict answer format.
    batch_bodies = {line["body"]["messages"][0]["content"]: line["body"]
                    for upload in fake.uploads for line in upload["lines"]}
    assert all(body == batch_bodies[body["messages"][0]["content"]] for body in direct.bodies)
    assert {body["max_completion_tokens"] for body in direct.bodies} == {MAIN_CAP}

    results = _results(folder)
    for dataset in MAIN_DATASETS:
        assert [r["id"] for r in results[dataset]] == [r["id"] for r in by_dataset[dataset]]
        assert all(set(r) == RECORD_FIELDS for r in results[dataset])
        assert all(set(a) == ATTEMPT_FIELDS for r in results[dataset] for a in r["attempts"])
    fine, lost = results["goemotions"]
    assert [a["via"] for a in fine["attempts"]] == ["batch"] and fine["status"] == "usable"
    assert lost["status"] == "usable" and lost["response"] == json.loads(GOOD) and lost["repair"] is None
    batch_attempt, direct_attempt = lost["attempts"]
    assert batch_attempt["via"] == "batch" and "batch_expired" in batch_attempt["provider_failure"]
    assert direct_attempt == {"round": 0, "label": "direct", "provider_failure": None, "provider_resends": 0,
                              "status": "generated", "finish_reason": "stop", "returned_model": None,
                              "usage": {"input_tokens": 100, "cached_input_tokens": 0, "output_tokens": 2,
                                        "reasoning_output_tokens": 0},
                              "text": GOOD, "result_line_bytes": None, "failure": None, "repair": None,
                              "via": "direct"}
    fenced, retried = results["civic"]
    assert fenced["status"] == "usable" and fenced["repair"]["operations"] == ["removed_json_fence"]
    assert [a["via"] for a in fenced["attempts"]] == ["batch", "direct"]
    # An unusable answer without batch is retried without batch, under its own attempt label.
    assert retried["status"] == "usable" and [a["via"] for a in retried["attempts"]] == ["batch", "direct", "direct"]
    assert [a["label"] for a in retried["attempts"][1:]] == ["direct", "direct.answer-retry-1"]
    assert [a["failure"] is None for a in retried["attempts"][1:]] == [False, True]
    late = results["persuasion"][1]
    assert late["status"] == "usable" and [(a["via"], a["round"]) for a in late["attempts"]] == [
        ("batch", 0), ("batch", 1), ("direct", 1)]

    # Running either command again sends nothing and writes the same bytes; the batch run keeps the direct answers.
    created, after = len(fake.created), _bytes(folder)
    again = _send_main(folder, by_dataset, sizing, fake)
    assert len(fake.created) == created and _bytes(folder) == after
    assert again["not_run"]["total"]["count"] == 0
    assert again["datasets"]["civic"] == {**summary["datasets"]["civic"], "answers": {
        "usable": 2, "unusable": 0, "provider_failure": 0}, "sent_without_batch": 2}
    assert _send_direct(folder, by_dataset, sizing, direct)["calls_sent_now"] == 0
    assert direct.calls == {"goemotions-lost": 1, "civic-fenced": 1, "civic-retried": 2, "persuasion-late-lost": 1}
    assert _bytes(folder) == after
    send_batches.main(arguments + ["--direct"])
    plan = json.JSONDecoder().raw_decode(capsys.readouterr().out)[0]
    assert plan["to_send"]["total"]["count"] == 0 and plan["cost_record_exists"] is True
    assert plan["already_sent_without_batch"]["civic"] == [
        {"id": "id-civic-fenced", "status": "usable", "reason": None, "answer_retries_left_to_send": False},
        {"id": "id-civic-retried", "status": "usable", "reason": None, "answer_retries_left_to_send": False}]

    # Its own cost record beside the batch run's, with its own spending limit.
    direct_record = _ledger(folder / "main" / "direct-ledger.sqlite")
    assert direct_record["limit_usd"] == 0.5 and direct_record["requests_by_status"] == {"succeeded": 5}
    assert _ledger(folder / "main" / "ledger.sqlite")["limit_usd"] == 1.0


def test_a_provider_error_on_a_direct_call_stops_sending_and_is_never_sent_again(tmp_path, policy, monkeypatch,
                                                                                 capsys):
    folder = tmp_path / "synthetic"
    names = {"goemotions": ["fine", "broken"], "civic": ["lost"], "persuasion": ["fine"], "quali_trends": ["fine"]}
    by_dataset, sizing, fake, summary = _batch_with_not_run(
        folder, names=names, not_run=("goemotions-broken", "civic-lost"))
    direct = FakeDirect({"civic-lost": [GOOD]}, errors={"goemotions-broken": FakeServerError()})
    _offline(monkeypatch, direct)
    policy()
    arguments = ["main", "--folder", str(folder), "--direct"]

    # The failed call is recorded as a failed attempt; nothing more is sent; the command stops with one line.
    _stops(capsys, arguments + ["--send", "--limit-usd", "0.50"], "id-goemotions-broken failed at the provider")
    assert direct.calls == {"goemotions-broken": 1}
    broken = _results(folder)["goemotions"][1]
    assert broken["status"] == "provider_failure" and [a["via"] for a in broken["attempts"]] == ["batch", "direct"]
    assert broken["attempts"][1]["provider_failure"] == "direct request failed_or_unknown_usage (server_error)"
    assert _results(folder)["civic"][0]["status"] == "provider_failure"
    # The outcome is unknown, so the cost record keeps the call's whole reservation.
    record = _ledger(folder / "main" / "direct-ledger.sqlite")
    assert record["requests_by_status"] == {"failed_or_unknown_usage": 1} and record["reserved_or_unknown_usd"] > 0

    # The dry run shows what a new send would do: the failed call is not sent again, the other request is.
    send_batches.main(arguments)
    plan = json.JSONDecoder().raw_decode(capsys.readouterr().out)[0]
    assert plan["to_send"]["total"]["count"] == 1 and plan["to_send"]["datasets"]["civic"]["count"] == 1
    assert plan["already_sent_without_batch"]["goemotions"] == [
        {"id": "id-goemotions-broken", "status": "provider_failure",
         "reason": "direct request failed_or_unknown_usage (server_error)", "answer_retries_left_to_send": False}]

    # Running it again: the cost record refuses the failed attempt (the shared rule), the request not tried is sent.
    send_batches.main(arguments + ["--send", "--limit-usd", "0.50"])
    assert direct.calls == {"goemotions-broken": 1, "civic-lost": 1}
    results = _results(folder)
    assert results["goemotions"][1] == broken and results["civic"][0]["status"] == "usable"
    # The batch run, collected again, keeps both.
    assert _send_main(folder, by_dataset, sizing, fake)["not_run"]["datasets"]["goemotions"]["requests"] == [
        {"id": "id-goemotions-broken", "reason": "direct request failed_or_unknown_usage (server_error)",
         "sent_without_batch": True}]
    assert _results(folder) == results


def test_requests_without_batch_follow_the_release_gate(tmp_path, policy, registered, monkeypatch, capsys):
    folder = tmp_path / "real"
    names = {"goemotions": ["fine", "lost"], "civic": ["fine"], "persuasion": ["fine"], "quali_trends": ["fine"]}
    _batch_with_not_run(folder, names=names, not_run=("goemotions-lost",), origin="real", gate=GATE)
    registered(folder)
    direct = FakeDirect({"goemotions-lost": [GOOD]})
    _offline(monkeypatch, direct)
    arguments = ["main", "--folder", str(folder), "--direct"]
    for origin in ("synthetic", "real"):  # gate off: real requests are refused, and so is Data-Origin real
        policy(origin=origin)
        _stops(capsys, arguments, "Preregistration-Published")
        _stops(capsys, arguments + ["--send", "--limit-usd", "0.50"], "Preregistration-Published")
    policy(origin="synthetic", gate=GATE_ON)
    _stops(capsys, arguments + ["--send", "--limit-usd", "0.50"], "marked as 'real' data, but Data-Origin is synthetic")
    assert direct.calls == {} and not (folder / "main" / "direct-ledger.sqlite").exists()
    policy(origin="real", gate=GATE_ON)
    send_batches.main(arguments + ["--send", "--limit-usd", "0.50"])
    assert direct.calls == {"goemotions-lost": 1} and _results(folder)["goemotions"][1]["status"] == "usable"


def test_the_direct_cost_record_has_its_own_spending_limit(tmp_path, policy, monkeypatch, capsys):
    folder = tmp_path / "synthetic"
    by_dataset, sizing, fake, summary = _batch_with_not_run(folder)
    direct = FakeDirect(DIRECT_TEXTS)
    _offline(monkeypatch, direct)
    policy()
    arguments = ["main", "--folder", str(folder), "--direct", "--send"]
    before = _bytes(folder)
    # Too small for one call's reservation: nothing is sent, the answers so far stay, the batch record is untouched.
    _stops(capsys, arguments + ["--limit-usd", "0.000001"], "would exceed the total API limit")
    assert direct.calls == {} and _bytes(folder) == before
    record = _ledger(folder / "main" / "direct-ledger.sqlite")
    assert record["limit_usd"] == 0.000001 and record["requests_by_status"] == {}
    assert _ledger(folder / "main" / "ledger.sqlite")["limit_usd"] == 1.0
    # Fixed once the record exists, as every cost record's.
    _stops(capsys, arguments + ["--limit-usd", "5"], "spending limit cannot be changed")
    assert direct.calls == {}


def test_the_direct_run_needs_the_results_of_the_batch_run(tmp_path, policy, capsys):
    folder = tmp_path / "synthetic"
    _main_files(folder)
    policy()
    _stops(capsys, ["main", "--folder", str(folder), "--direct"],
           "No results file of goemotions")
    assert not (folder / "main").exists()
