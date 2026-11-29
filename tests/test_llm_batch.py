"""The Batch API path of the metered client on a fake Batch API; no network, no provider call."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time

import pytest

from study_common.cutter_io import ContractError, canonical_json
from study_common.llm.ledger import BudgetLedger
from study_common.llm_batch.client import MeteredClient
from study_common.llm_batch.batch import BatchesPending, MeteredBatch, embed_texts_in_batches
from study_common.llm.errors import BudgetExceeded
from study_common.llm.pricing import MODELS, batch_price, generation_reservation, input_token_bound


class Interrupted(BaseException):
    """A crash: not caught by the runner's tolerance for failed provider calls."""


def response_body(text, input_tokens=100, cached_tokens=0, output_tokens=2):
    """A Chat Completions body as a batch output line carries it."""
    return {"id": "chatcmpl-x", "object": "chat.completion", "model": "gpt-6-luna",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": text, "refusal": None}}],
            "usage": {"prompt_tokens": input_tokens, "completion_tokens": output_tokens,
                      "total_tokens": input_tokens + output_tokens,
                      "prompt_tokens_details": {"cached_tokens": cached_tokens},
                      "completion_tokens_details": {"reasoning_tokens": 0}}}


def token_logprobs(text, top_logprobs):
    """``choices[0].logprobs`` of a Chat Completions answer: its top list may be shorter than asked (gpt-6-luna gave
    1, 2 and 4 of 5 in a direct test)."""
    alternatives = [{"token": text, "logprob": -0.4780358, "bytes": list(text.encode())},
                    {"token": "Ä", "logprob": -1.2034719e-05, "bytes": [195, 132]},
                    {"token": "(", "logprob": -0.96721, "bytes": [40]}]
    return {"content": [{**alternatives[0], "top_logprobs": alternatives[:min(top_logprobs, 2)]}], "refusal": None}


def embedding_body(text):
    return {"object": "list", "model": "text-embedding-3-small",
            "data": [{"object": "embedding", "index": 0, "embedding": [len(text) / 4] + [0.5] * 1535}],
            "usage": {"prompt_tokens": len(text), "total_tokens": len(text)}}


class FakeBatchAPI:
    """Files and batches of the Batch API in memory. A request's prompt decides its fate: ``expire`` and
    ``server_error`` map a prompt to how many of its attempts fail so; other requests are answered by ``answer``."""

    def __init__(self, answer=lambda prompt: "B", polls_until_done=1, usage=None):
        self.files = type("Files", (), {"create": self.create_file, "content": self.file_content})()
        self.batches = type("Batches", (), {"create": self.create_batch, "retrieve": self.retrieve_batch,
                                            "list": self.list_batches, "cancel": self.cancel_batch})()
        self.answer, self.polls_until_done, self.usage = answer, polls_until_done, usage or {}
        self.stored, self.uploads, self.created, self.attempts = {}, [], [], {}
        self.expire, self.server_error = {}, {}
        self.refuse_queue = 0
        self.lose_create_responses = 0
        self.crash_after_create = False
        self.most_active = 0

    def create_file(self, file, purpose):
        name, stream = file
        data = stream.read()
        file_id = f"file-{len(self.stored) + 1}"
        self.stored[file_id] = data
        lines = [json.loads(line) for line in data.splitlines()]
        self.uploads.append({"purpose": purpose, "name": name, "bytes": len(data), "lines": lines})
        return {"id": file_id}

    def file_content(self, file_id):
        data = self.stored[file_id]
        return type("Content", (), {"read": lambda self: data})()

    def active(self):
        return sum(batch["status"] not in ("completed", "failed", "expired", "cancelled") for batch in self.created)

    def create_batch(self, input_file_id, endpoint, completion_window, metadata):
        assert endpoint in ("/v1/chat/completions", "/v1/embeddings") and completion_window == "24h"
        batch = {"id": f"batch_{len(self.created) + 1}", "status": "validating", "input_file_id": input_file_id,
                 "endpoint": endpoint,
                 "metadata": dict(metadata), "created_at": int(time.time()), "polls": 0, "output_file_id": None,
                 "error_file_id": None, "errors": None, "request_counts": {"total": 0, "completed": 0, "failed": 0}}
        self.created.append(batch)
        self.most_active = max(self.most_active, self.active())
        if self.crash_after_create:
            self.crash_after_create = False
            raise Interrupted()
        if self.lose_create_responses:
            self.lose_create_responses -= 1
            raise ConnectionError("the response was lost")
        return dict(batch)

    def retrieve_batch(self, batch_id):
        batch = next(batch for batch in self.created if batch["id"] == batch_id)
        batch["polls"] += 1
        if batch["status"] == "cancelling":
            batch.update(status="cancelled", cancelled_at=batch["created_at"] + 9)
        elif batch["status"] == "validating" and self.refuse_queue:
            self.refuse_queue -= 1
            batch.update(status="failed", errors={"data": [{"code": "token_limit_exceeded", "message": "secret org text"}]})
        elif batch["status"] == "validating" and batch["polls"] >= self.polls_until_done:
            self.finish(batch)
        return dict(batch)

    def cancel_batch(self, batch_id):
        batch = next(batch for batch in self.created if batch["id"] == batch_id)
        batch["status"] = "cancelling"
        return dict(batch)

    def finish(self, batch):
        outputs, errors = [], []
        for line in self.stored[batch["input_file_id"]].splitlines():
            request = json.loads(line)
            assert request["url"] == batch["endpoint"]
            embedding = batch["endpoint"] == "/v1/embeddings"
            prompt = request["body"]["input"] if embedding else request["body"]["messages"][0]["content"]
            attempt = self.attempts[prompt] = self.attempts.get(prompt, 0) + 1
            if attempt <= self.expire.get(prompt, 0):
                errors.append({"id": "x", "custom_id": request["custom_id"], "response": None,
                               "error": {"code": "batch_expired", "message": "expired"}})
            elif attempt <= self.server_error.get(prompt, 0):
                errors.append({"id": "x", "custom_id": request["custom_id"], "error": None,
                               "response": {"status_code": 500, "body": {"error": {"code": "server_error", "message": "m"}}}})
            else:
                body = embedding_body(prompt) if embedding else response_body(self.answer(prompt), **self.usage)
                if request["body"].get("logprobs"):
                    body["choices"][0]["logprobs"] = token_logprobs(self.answer(prompt), request["body"]["top_logprobs"])
                outputs.append({"id": "x", "custom_id": request["custom_id"], "error": None,
                                "response": {"status_code": 200, "request_id": "r", "body": body}})
        outputs.reverse()  # the output order need not match the input order
        for kind, lines in (("output_file_id", outputs), ("error_file_id", errors)):
            if lines:
                file_id = f"file-{len(self.stored) + 1}"
                self.stored[file_id] = "".join(json.dumps(line) + "\n" for line in lines).encode()
                batch[kind] = file_id
        total = len(outputs) + len(errors)
        batch.update(status="completed", completed_at=batch["created_at"] + 5,
                     request_counts={"total": total, "completed": len(outputs), "failed": len(errors)})

    def list_batches(self, limit=100):
        return [dict(batch) for batch in reversed(self.created)]


def messages(prompt):
    return [{"role": "user", "content": prompt}]


def runner(tmp_path, fake, limit="1.00", **options):
    ledger = BudgetLedger(tmp_path / "ledger.sqlite", limit)
    client = MeteredClient(ledger, fake, model_id="gpt-6-luna", endpoint="/v1/chat/completions")
    settings = {"poll_initial_seconds": 0, "poll_max_seconds": 0, "max_output_tokens": 16, "sleep": lambda seconds: None,
                **options}
    return MeteredBatch(client, stage="answers", validate_messages=lambda final: None, **settings)


def prompts(*names):
    return lambda: [messages(name) for name in names]


def reservation(prompt, max_output_tokens=16):
    bound = input_token_bound(len(canonical_json(messages(prompt)).encode()), 1)
    return generation_reservation(batch_price(MODELS["gpt-6-luna"]), bound, max_output_tokens)


def test_batch_price_is_half_the_standard_price_as_on_the_pricing_page():
    price = batch_price(MODELS["gpt-6-luna"])
    # Pricing page, Batch tab: $0.05 input, $0.005 cached input, $0.25 output per million tokens.
    assert (price.input_rate, price.cached_input_rate, price.output_rate) == (50, 5, 250)
    assert price.interface == "openai_batch" and "batch" in price.price_source
    with pytest.raises(ValueError):
        batch_price(MODELS["claude-opus-5-5"])


def test_files_are_split_under_the_request_limit_and_results_map_back_in_any_order(tmp_path):
    fake = FakeBatchAPI(answer=lambda prompt: prompt.upper())
    batch = runner(tmp_path, fake, max_requests_per_file=3)
    names = [f"p{i}" for i in range(7)]
    report = batch.run(prompts(*names, "p0", "p3"))  # repeated requests are sent once
    assert [len(upload["lines"]) for upload in fake.uploads] == [3, 3, 1]
    assert all(upload["purpose"] == "batch" for upload in fake.uploads)
    custom_ids = [line["custom_id"] for upload in fake.uploads for line in upload["lines"]]
    assert len(set(custom_ids)) == 7 and all(len(custom_id) == 32 for custom_id in custom_ids)
    body = fake.uploads[0]["lines"][0]["body"]
    assert body == {"model": "gpt-6-luna", "messages": messages(body["messages"][0]["content"]),
                    "max_completion_tokens": 16, "reasoning_effort": "none"}  # no temperature
    assert report["counts"]["duplicate_requests"] == 2 and report["counts"]["requests_planned"] == 7
    results = batch.results([messages(name) for name in reversed(names)])
    assert [record["result"]["text"] for record in results] == [name.upper() for name in reversed(names)]
    assert all(record["result"]["interface"] == "openai_batch_chat_completions" and record["failure"] is None
               for record in results)
    assert not list((tmp_path / "ledger.sqlite.batches").iterdir())  # request files go once collected


def test_files_are_split_under_the_byte_and_queue_limits(tmp_path):
    fake = FakeBatchAPI()
    names = [f"prompt number {i} " + "x" * 300 for i in range(6)]
    line_bytes = len(json.dumps({"custom_id": "c" * 32, "method": "POST", "url": "/v1/responses",
                                 "body": {"messages": messages(names[0])}}).encode()) + 200
    runner(tmp_path / "bytes", fake, max_bytes_per_file=2 * line_bytes).run(prompts(*names))
    assert [len(upload["lines"]) for upload in fake.uploads] == [2, 2, 2]
    assert all(upload["bytes"] <= 2 * line_bytes for upload in fake.uploads)
    queued = FakeBatchAPI(polls_until_done=2)
    report = runner(tmp_path / "queue", queued, queue_token_limit=2 * line_bytes // 3).run(prompts(*names))
    assert [len(upload["lines"]) for upload in queued.uploads] == [2, 2, 2]
    assert queued.most_active == 1  # each file waits until the queue has room
    assert all(batch["estimated_input_tokens"] <= 2 * line_bytes // 3 for batch in report["batches"])


def test_spend_is_priced_at_batch_rates_and_a_second_run_answers_from_the_ledger(tmp_path):
    fake = FakeBatchAPI(usage={"input_tokens": 1000, "cached_tokens": 200, "output_tokens": 10})
    batch = runner(tmp_path, fake)
    report = batch.run(prompts("a", "b", "c"))
    cost = 800 * 50 + 200 * 5 + 10 * 250  # nanodollars at gpt-6-luna batch rates
    snapshot = batch.ledger.snapshot()
    assert snapshot["accounted_usd"] == pytest.approx(3 * cost / 1e9) and snapshot["reserved_or_unknown_usd"] == 0
    assert report["spend_usd"] == pytest.approx(3 * cost / 1e9)
    first = batch.results([messages("a")])[0]
    assert first["attempts"][0]["spend_usd"] == pytest.approx(cost / 1e9) and first["attempts"][0]["cache_hit"] is False
    assert first["result"]["usage"] == {"input_tokens": 1000, "cached_input_tokens": 200, "output_tokens": 10,
                                        "reasoning_output_tokens": 0}
    again = runner(tmp_path, fake)
    again.run(prompts("a", "b", "c"))
    assert len(fake.created) == 1 and again.counts["answered_before"] == 3
    record = again.results([messages("b")])[0]
    assert record["attempts"][0]["cache_hit"] is True and record["attempts"][0]["spend_usd"] == 0.0


def test_a_restart_collects_submitted_batches_instead_of_submitting_again(tmp_path):
    fake = FakeBatchAPI(polls_until_done=3)
    with pytest.raises(BatchesPending) as pending:
        runner(tmp_path, fake, wait_seconds=0).run(prompts("a", "b"))
    assert pending.value.batches == ["batch_1"] and len(fake.uploads) == 1
    resumed = runner(tmp_path, fake)
    resumed.run(prompts("a", "b"))
    assert len(fake.created) == 1 and len(fake.uploads) == 1
    assert resumed.counts["in_open_batches"] == 2 and resumed.counts["batches_resumed"] == 1
    assert [record["result"]["text"] for record in resumed.results([messages("a"), messages("b")])] == ["B", "B"]


def test_a_batch_created_before_a_crash_or_a_lost_response_is_found_not_created_again(tmp_path):
    fake = FakeBatchAPI()
    fake.crash_after_create = True
    with pytest.raises(Interrupted):
        runner(tmp_path, fake).run(prompts("a"))
    resumed = runner(tmp_path, fake)
    resumed.run(prompts("a"))
    assert len(fake.created) == 1 and resumed.counts["batches_found_after_restart"] == 1
    assert resumed.results([messages("a")])[0]["result"]["text"] == "B"
    lost = FakeBatchAPI()
    lost.lose_create_responses = 1
    runner(tmp_path / "lost", lost).run(prompts("x"))
    assert len(lost.created) == 1


def test_requests_not_run_are_sent_once_more_in_a_later_batch_then_stand_as_failures(tmp_path):
    fake = FakeBatchAPI()
    fake.expire = {"expired once": 1, "expired twice": 2}
    fake.server_error = {"server error once": 1}
    batch = runner(tmp_path, fake)
    report = batch.run(prompts("fine", "expired once", "expired twice", "server error once"))
    assert [len(upload["lines"]) for upload in fake.uploads] == [4, 3]
    retried = {line["body"]["messages"][0]["content"] for line in fake.uploads[1]["lines"]}
    assert retried == {"expired once", "expired twice", "server error once"}
    assert report["counts"]["requests_retried"] == 3 and report["counts"]["requests_not_processed"] == 4
    fine, once, twice, server = batch.results([messages(p) for p in ("fine", "expired once", "expired twice", "server error once")])
    assert [a["label"] for a in once["attempts"]] == ["", "batch-retry-1"] and once["result"]["text"] == "B"
    assert once["attempts"][0] == {"label": "", "mode": "batch", "provider_batch_id": "batch_1",
                                   "status": "provider_error", "error": "batch request not_processed (batch_expired)"}
    assert server["result"]["operator_attempt_label"] == "batch-retry-1"
    assert twice["result"] is None and len(twice["attempts"]) == 2
    assert twice["failure"] == "batch request not_processed (batch_expired)"
    with sqlite3.connect(tmp_path / "ledger.sqlite") as connection:
        not_run = connection.execute("SELECT COUNT(*), SUM(charged_nanodollars) FROM provider_requests WHERE status='not_processed'").fetchone()
    assert not_run == (4, 0)  # not run, not charged
    assert batch.ledger.snapshot()["reserved_or_unknown_usd"] == 0
    again = runner(tmp_path, fake)  # a new run does not send it a third time
    again.run(prompts("expired twice"))
    assert len(fake.created) == 2 and again.counts["not_processed_after_retries"] == 1


def test_a_batch_refused_for_the_queue_limit_is_submitted_again_without_counting_as_a_retry(tmp_path):
    fake = FakeBatchAPI()
    fake.refuse_queue = 1
    batch = runner(tmp_path, fake)
    report = batch.run(prompts("a", "b"))
    assert len(fake.created) == 2 and len(fake.uploads) == 1
    assert fake.created[0]["input_file_id"] == fake.created[1]["input_file_id"]
    assert report["counts"]["queue_limit_refusals"] == 1 and "requests_retried" not in report["counts"]
    assert all(record["attempts"][0]["label"] == "" for record in batch.results([messages("a"), messages("b")]))
    assert b"secret org text" not in (tmp_path / "ledger.sqlite").read_bytes()


def test_reservations_wait_for_room_and_stop_when_nothing_can_free_it(tmp_path):
    per_request = reservation("a")
    limit = f"{(3 * per_request + 999) // 1000 / 1e6:.6f}"  # room for three requests' reservations
    fake = FakeBatchAPI()
    batch = runner(tmp_path, fake, limit=limit, max_requests_per_file=2)
    batch.run(prompts("a", "b", "c", "d"))
    assert [len(upload["lines"]) for upload in fake.uploads] == [2, 2] and fake.most_active == 1
    small = FakeBatchAPI()
    with pytest.raises(BudgetExceeded):
        runner(tmp_path / "small", small, limit=f"{per_request / 1e9:.9f}", max_requests_per_file=2).run(prompts("a", "b"))
    assert small.uploads == []


def test_the_ledger_stays_small_at_scale(tmp_path):
    """Cost is a test: 2,000 answered requests with 4,000-character prompts, bytes per request in the ledger."""
    fake = FakeBatchAPI(usage={"input_tokens": 1000, "output_tokens": 8})
    batch = runner(tmp_path, fake, max_requests_per_file=1000)
    started = time.perf_counter()
    batch.run(lambda: (messages(f"{i:06d} " + "passage text " * 307) for i in range(2000)))
    seconds = time.perf_counter() - started
    ledger_bytes = (tmp_path / "ledger.sqlite").stat().st_size
    print(json.dumps({"requests": 2000, "prompt_characters": 3998, "ledger_bytes": ledger_bytes,
                      "bytes_per_request": ledger_bytes // 2000, "wall_seconds": round(seconds, 2)}))
    assert ledger_bytes / 2000 < 300  # keeping each prompt twice would take more than 8,000 bytes per request


def test_a_schema_1_ledger_is_rebuilt_and_its_answers_still_found(tmp_path):
    path = tmp_path / "old.sqlite"
    request = {"model": "gpt-6-luna", "input": [{"role": "user", "content": "x" * 500}]}
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE provider_budget (singleton INTEGER PRIMARY KEY CHECK(singleton=1), limit_nanodollars INTEGER NOT NULL)")
        connection.execute("INSERT INTO provider_budget VALUES (1, 1000000000)")
        connection.execute("CREATE TABLE provider_requests (request_id INTEGER PRIMARY KEY, stage TEXT NOT NULL, request_json TEXT NOT NULL, reserved_nanodollars INTEGER NOT NULL, charged_nanodollars INTEGER NOT NULL, status TEXT NOT NULL, result_json TEXT, created_at REAL NOT NULL, UNIQUE(stage, request_json))")
        connection.execute("INSERT INTO provider_requests VALUES (1, 'answers', ?, 900, 700, 'succeeded', ?, 0)",
                           (canonical_json(request), canonical_json({"text": "old answer"})))
    ledger = BudgetLedger(path)
    assert ledger.cached("answers", request)["result"] == {"text": "old answer"}
    assert ledger.reserve("answers", request, 5)["cache_hit"] is True
    other = {"model": "gpt-6-luna", "input": [{"role": "user", "content": "y" * 500}]}
    ledger.reserve("answers", other, 5)
    with sqlite3.connect(path) as connection:
        table = connection.execute("SELECT sql FROM sqlite_master WHERE name='provider_requests'").fetchone()[0]
        outline = connection.execute("SELECT request_json FROM provider_requests WHERE request_id=2").fetchone()[0]
    assert "UNIQUE" not in table and json.loads(outline)["input"][0]["content"] == {"characters": 500}
    assert ledger.snapshot()["accounted_usd"] == pytest.approx(705 / 1e9)
    assert BudgetLedger(path).cached("answers", request)["result"] == {"text": "old answer"}  # opened again: no rebuild


def test_files_of_at_most_the_request_setting_go_side_by_side_in_waves_within_the_queue_limit(tmp_path):
    assert MeteredBatch.__init__.__kwdefaults__["max_requests_per_file"] == 5_000
    fake = FakeBatchAPI(polls_until_done=2)
    report = runner(tmp_path / "side", fake, max_requests_per_file=2).run(prompts(*"abcdef"))
    assert [len(upload["lines"]) for upload in fake.uploads] == [2, 2, 2] and fake.most_active == 3
    per_file = report["batches"][0]["estimated_input_tokens"]
    waves = FakeBatchAPI(polls_until_done=2)
    runner(tmp_path / "waves", waves, max_requests_per_file=2, queue_token_limit=2 * per_file + 1).run(prompts(*"abcdef"))
    assert len(waves.created) == 3 and waves.most_active == 2  # two side by side, the third once one has finished


def test_cancel_records_the_batch_as_cancelled_without_retries(tmp_path):
    fake = FakeBatchAPI(polls_until_done=100)
    with pytest.raises(BatchesPending):
        runner(tmp_path, fake, wait_seconds=0).run(prompts("a", "b"))
    report = runner(tmp_path, fake).cancel()
    assert fake.created[0]["status"] == "cancelled" and report["counts"]["batches_cancel_requested"] == 1
    assert report["batches"][0]["state"] == "cancelled" and report["batches"][0]["requests_by_status"] == {"not_processed": 2}
    assert len(fake.uploads) == 1 and "requests_retried" not in report["counts"]
    with sqlite3.connect(tmp_path / "ledger.sqlite") as connection:
        assert connection.execute("SELECT state, provider_status FROM provider_batches").fetchall() == [("cancelled", "cancelled")]


def test_embeddings_in_batches_return_vectors_in_order_metered_at_the_standard_rate(tmp_path):
    fake = FakeBatchAPI()
    fake.expire = {"lost twice": 2}
    ledger = BudgetLedger(tmp_path / "ledger.sqlite", "0.10")
    texts = ["alpha", "beta beta", "alpha", "lost twice"]
    out = embed_texts_in_batches(ledger, texts, client=fake, poll_initial_seconds=0, poll_max_seconds=0,
                                 sleep=lambda seconds: None)
    assert fake.uploads[0]["lines"][0]["body"] == {"model": "text-embedding-3-small", "input": "alpha",
                                                   "encoding_format": "float"}
    assert [len(upload["lines"]) for upload in fake.uploads] == [3, 1]  # "alpha" once; the expired text once more
    first, second, again, lost = out["vectors"]
    assert len(first) == 1536 and first[0] == pytest.approx(5 / 4) and first[1] == 0.5 and list(again) == list(first)
    assert second[0] == pytest.approx(9 / 4) and lost is None
    assert out["failures"] == {3: "batch request not_processed (batch_expired)"}
    assert ledger.snapshot()["accounted_usd"] == pytest.approx((5 + 9) * 20 / 1e9)  # $0.02 per million tokens
    assert out["report"]["endpoint"] == "/v1/embeddings" and out["report"]["price"]["input_usd_per_million"] == 0.02
    cached = embed_texts_in_batches(ledger, ["beta beta"], client=fake, poll_initial_seconds=0, sleep=lambda s: None)
    assert len(fake.created) == 2 and list(cached["vectors"][0]) == list(second)


def test_without_top_logprobs_bodies_keys_files_and_results_are_those_of_before(tmp_path):
    """Golden values without the log-prob option: bodies, keys and reservations stay exactly these."""
    assert MeteredBatch.__init__.__kwdefaults__["top_logprobs"] is None
    fake = FakeBatchAPI(answer=lambda prompt: prompt.upper())
    batch = runner(tmp_path, fake)
    body, key, _ = batch.request_plan(messages("a"))
    assert list(body) == ["model", "messages", "max_completion_tokens", "reasoning_effort"]
    assert batch.request_keys(messages("a")) == [
        "c0fde3704222d6f71b4d65da66e30ee42952e97de9d3cf32ba05ff57cfd990ab",
        "3c8307e320e6a12ff840f57c7807fedef7de928eae84a44ad95feb0a60c6321b"] and key == batch.request_keys(messages("a"))[0]
    batch.run(prompts("a", "b"))
    uploaded = fake.stored[fake.created[0]["input_file_id"]]
    assert hashlib.sha256(uploaded).hexdigest() == "27220499b9b04ad95c5421e60290566fd293301e3e4abfb1c90fe6cece3e06c3"
    result = batch.results([messages("a")])[0]["result"]
    assert sorted(result) == ["cache_hit", "cost_status", "incremental_token_priced_spend_usd", "interface", "model_id",
                              "operator_attempt_label", "origin", "price_checked", "price_source", "provider_batch_id",
                              "provider_response_status", "reasoning", "status", "text", "token_priced_spend_usd", "usage"]
    assert (result["text"], result["status"], result["provider_response_status"]) == ("A", "generated", "stop")
    assert not list(tmp_path.glob("*.logprobs.sqlite"))


def test_top_logprobs_asks_for_them_and_keeps_each_answers_logprobs_raw(tmp_path):
    fake = FakeBatchAPI(answer=lambda prompt: prompt.upper())
    plain_body, plain_key, plain_reserved = runner(tmp_path / "plain", fake, max_output_tokens=5).request_plan(messages("a"))
    batch = runner(tmp_path, fake, max_output_tokens=5, top_logprobs=3, keep_outputs=True)
    body, key, reserved = batch.request_plan(messages("a"))
    assert list(body) == ["model", "messages", "max_completion_tokens", "reasoning_effort", "logprobs", "top_logprobs"]
    assert body == {**plain_body, "logprobs": True, "top_logprobs": 3}  # still no temperature
    assert key != plain_key and reserved == plain_reserved == reservation("a", 5)  # same token bounds, same reservation
    batch.run(prompts("a", "b"))
    assert [line["body"] for line in fake.uploads[0]["lines"]] == [body, batch.request_plan(messages("b"))[0]]
    a, b = batch.results([messages("a"), messages("b")])
    assert a["result"]["text"] == "A" and a["result"]["logprobs"] == token_logprobs("A", 3)  # unchanged, short top list
    assert b["result"]["logprobs"] == token_logprobs("B", 3) and a["result"]["top_logprobs"] == 3
    assert not list(tmp_path.glob("*.logprobs.sqlite"))  # one place only: the provider's output file, kept
    output = (tmp_path / "ledger.sqlite.batches" / "batch_1.output.jsonl").read_bytes().splitlines()
    kept = sorted((json.loads(line)["response"]["body"]["choices"][0]["logprobs"] for line in output), key=str)
    assert kept == sorted([token_logprobs("A", 3), token_logprobs("B", 3)], key=str)  # the provider's order may differ
    again = runner(tmp_path, fake, max_output_tokens=5, top_logprobs=3, keep_outputs=True)  # later: ledger and files
    again.run(prompts("a"))
    assert len(fake.created) == 1 and again.results([messages("a")])[0]["result"]["logprobs"] == token_logprobs("A", 3)
    over = FakeBatchAPI(usage={"output_tokens": 6})  # above the cap of 5: the token bound still stops the stage
    over_batch = runner(tmp_path / "over", over, max_output_tokens=5, top_logprobs=3, keep_outputs=True)
    with pytest.raises(BudgetExceeded):
        over_batch.run(prompts("a"))
    assert over_batch.results([messages("a")])[0]["result"] is None
    for wrong in (0, 6, True, "5"):
        with pytest.raises(ContractError):
            runner(tmp_path / "wrong", fake, top_logprobs=wrong, keep_outputs=True)
    with pytest.raises(ContractError):
        MeteredBatch(batch.metered, stage="embeddings", kind="embedding", top_logprobs=1, keep_outputs=True)
    with pytest.raises(ContractError, match="keep_outputs"):  # asked for, they must be kept
        runner(tmp_path / "unkept", fake, max_output_tokens=5, top_logprobs=3)


def test_kept_outputs_are_the_providers_files_byte_for_byte_and_each_attempt_has_its_line(tmp_path):
    fake = FakeBatchAPI(answer=lambda prompt: prompt.upper())
    fake.expire = {"b": 1}  # b's first attempt expires, its retry is answered in a second batch
    batch = runner(tmp_path, fake, max_output_tokens=5, top_logprobs=2, keep_outputs=True)
    batch.run(prompts("a", "b"))
    work = tmp_path / "ledger.sqlite.batches"
    assert sorted(path.name for path in work.iterdir()) == [
        "batch_1.errors.jsonl", "batch_1.input.jsonl", "batch_1.output.jsonl", "batch_2.input.jsonl", "batch_2.output.jsonl"]
    first, second = fake.created
    for created, name in ((first, "batch_1"), (second, "batch_2")):
        assert (work / f"{name}.input.jsonl").read_bytes() == fake.stored[created["input_file_id"]]
        assert (work / f"{name}.output.jsonl").read_bytes() == fake.stored[created["output_file_id"]]
    assert (work / "batch_1.errors.jsonl").read_bytes() == fake.stored[first["error_file_id"]]
    a, b = batch.results([messages("a"), messages("b")])
    line = json.loads(a["attempts"][0]["line"])
    assert line["response"]["body"]["choices"][0]["logprobs"] == token_logprobs("A", 2) == a["result"]["logprobs"]
    assert line["response"]["body"]["usage"]["prompt_tokens"] == 100  # the whole provider line, not selected fields
    assert a["attempts"][0]["line"].encode() in fake.stored[first["output_file_id"]]  # raw text, unchanged
    assert json.loads(b["attempts"][0]["line"])["error"]["code"] == "batch_expired"
    assert json.loads(b["attempts"][1]["line"])["response"]["body"]["choices"][0]["message"]["content"] == "B"
    again = runner(tmp_path, fake, max_output_tokens=5, top_logprobs=2, keep_outputs=True)  # a later run: the same lines
    again.run(prompts("a"))
    assert len(fake.created) == 2 and again.results([messages("a")])[0]["attempts"][0]["line"] == a["attempts"][0]["line"]
    plain = runner(tmp_path / "plain", FakeBatchAPI())
    plain.run(prompts("a"))
    assert "line" not in plain.results([messages("a")])[0]["attempts"][0]
    assert not list((tmp_path / "plain" / "ledger.sqlite.batches").iterdir())  # without the option nothing is kept


def test_batches_in_flight_bound_how_many_batches_are_at_the_provider_at_once(tmp_path):
    """Requests per batch and batches in flight: at most this many batches at once, the next one sent as one
    finishes."""
    fake = FakeBatchAPI(polls_until_done=2)
    report = runner(tmp_path, fake, max_requests_per_file=2, max_batches_in_flight=2).run(prompts(*"abcdefg"))
    assert [len(upload["lines"]) for upload in fake.uploads] == [2, 2, 2, 1] and fake.most_active == 2
    assert report["limits"]["batches_in_flight"] == 2 and report["counts"]["requests_succeeded"] == 7
    assert "batches_in_flight" not in runner(tmp_path / "default", FakeBatchAPI()).report()["limits"]
    for wrong in (0, 1.5, True):
        with pytest.raises(ContractError):
            runner(tmp_path / "wrong", fake, max_batches_in_flight=wrong)
