"""OpenAI's Batch API, metered on the same ledger as the synchronous client: generations and embeddings.

Two kinds of request: ``chat`` sends the Chat Completions body of :class:`.client.MeteredClient` with
``endpoint="/v1/chat/completions"`` (model, messages, max_completion_tokens, reasoning_effort; no temperature),
so that a synchronous
answer and a batch answer are the same request; ``embedding`` sends one text per request to ``/v1/embeddings``
(model, input, encoding_format float); see
:func:`embed_texts_in_batches`. ``/v1/responses`` is not used: a test batch of 25 requests there stayed
``in_progress`` with none of its requests completed for an hour.

Source: the Batch API guide (https://developers.openai.com/api/docs/guides/batch) and the model pages of
gpt-6-luna and text-embedding-3-small:

- input: a JSONL file uploaded with purpose ``batch``, one request per line (``custom_id``, ``method``, ``url``,
  ``body``), one model per file, at most 50,000 requests (embeddings: 50,000 inputs) and 200 MB per file;
- completion window ``24h``, the only value; statuses validating, failed, in_progress, finalizing, completed,
  expired, cancelling, cancelled;
- output: one line per successful request in the output file, failed and expired requests in the error file
  (expired: ``response`` null, error code ``batch_expired``), in any order: lines are mapped back by ``custom_id``;
- price: half the synchronous price (:func:`..pricing.batch_price`); only completed requests are charged. The
  pricing page lists no batch price for text-embedding-3-small, so embedding batches are metered at its Standard
  rate (at most twice what is billed);
- queue: the input tokens of a model's unfinished batches are capped per organization (gpt-6-luna: 20 million
  at the Build tier, 1 billion at Launch, 15 billion at Grow; text-embedding-3-small: 20 million, 500 million,
  4 billion; the account's own value is on its limits page).

How a stage runs (:meth:`MeteredBatch.run`):

1. Resume: the ledger's open batches of this runner's labels are taken up. A batch whose creation may have
   reached the provider before a crash (state ``creating``) is looked up there by its metadata tag, so nothing
   submitted is submitted again. Request files no open batch refers to are deleted.
2. Plan: every distinct request the caller yields is looked up in the ledger by its key (:mod:`.ledger`).
   Answered requests are not sent again, requests of an open batch are waited for, new ones are written into
   JSONL files in the work directory (``<ledger>.batches/`` by default), split so that no file exceeds
   :data:`MAX_REQUESTS_PER_FILE` requests (many smaller batches side by side),
   :data:`MAX_BYTES_PER_FILE` bytes or the queue limit (:data:`QUEUE_TOKEN_LIMIT`; tokens estimated as
   bytes / :data:`BYTES_PER_QUEUED_TOKEN`).
3. Submit: files go side by side, each reserved in the ledger (one reservation per request: the client's
   formula at batch prices), uploaded and created as a batch while its estimated tokens fit the queue beside
   the open batches and the ledger has room; the next wave follows as earlier batches finish. With nothing open and no room the stage
   stops (:class:`.errors.BudgetExceeded`).
4. Poll, first after :data:`POLL_INITIAL_SECONDS`, then 1.5 times longer each time up to :data:`POLL_MAX_SECONDS`
   (back to the first interval after a submission or a collection). A finished
   batch is collected: each output line is priced from its usage at
   batch rates and settled; error lines and requests without a line are ``not_processed`` (no charge). A batch
   refused at validation for the queue limit (``token_limit_exceeded``) is submitted again once another batch
   has finished, without counting as a retry.
5. Retry (:data:`UNPROCESSED_RETRIES`): a request not processed (expired, cancelled, refused, its batch failed)
   is sent once more in a later batch under the operator label ``batch-retry-1``; a second miss stands as a
   provider failure without an answer. Content is never judged here; the caller's retries are its own.

Collect only (``send_new=False``, for an operator who switches to synchronous requests in the middle of a run):
steps 1 and 4 as above, nothing planned, submitted or retried; batches never created at the provider are
given up without a charge, and the requests the ledger does not hold as answered batch requests are the caller's
to send another way.

Log-probabilities (``top_logprobs``, opt-in, for callers other than the study): chat bodies get
``"logprobs": true, "top_logprobs": n`` after their other fields. They are kept in one place only, the provider's
output files kept unchanged (``keep_outputs``, which ``top_logprobs`` requires; the ledger's result table has no
column for them, and the ledger stays small); :meth:`MeteredBatch.results` reads each answer's
``choices[0].logprobs`` from its kept line, unprocessed, as the result's ``logprobs``. gpt-6-luna refuses more than
:data:`MAX_TOP_LOGPROBS` (HTTP 400 in a direct test). Without ``top_logprobs`` bodies, ledger
keys, results and files do not depend on the option; the study does not use it.

Two further options for such callers, both off by default, so the study's runs are unchanged:

- ``keep_outputs``: each collected batch's files stay in the work directory exactly as they were: the request file
  as sent (``<provider batch id>.input.jsonl``) and the provider's output and error files byte for byte as
  downloaded (``.output.jsonl``, ``.errors.jsonl``), written before the batch is settled. :meth:`MeteredBatch.results`
  then gives each attempt its provider line as raw text (``line``).
- ``max_batches_in_flight``: at most this many batches at the provider at once, the next one sent as one finishes.
  With ``max_requests_per_file`` it bounds both the size of each batch and how many run at once (for
  example 10,000 requests per batch and 8 batches at once; the budget is checked before each
  batch).

Further options, each off or unchanged by default, so requests, ledger keys and files without them do not
depend on them; the values are the calling study's own settings:

- An answer format per request: a chat item may be ``{"messages": [...], "response_format": {...}}`` instead of a
  message list; the body then carries the provider's ``response_format`` exactly as given (a JSON schema the
  provider enforces, :func:`.client.check_response_format`). :meth:`MeteredBatch.results` takes the same items.
- The largest output cap: ``MeteredClient(max_output_tokens_limit=...)`` (default 2,048).
- ``delete_provider_files`` (needs ``keep_outputs``): after a batch is collected (its files kept locally and its
  requests settled), its request, output and error files are deleted at the provider; the request file of a batch
  given up before it ran, too. A failed deletion is listed in the report (``provider_files_not_deleted``).
- ``retries``: how often a request the provider did not run is sent again in a later batch (default 1).

:meth:`MeteredBatch.results` gives each request's final result and its attempts. The wait ends after
``wait_seconds`` with :class:`BatchesPending` (the provider's batch ids); running again with the same ledger
and work directory collects them. :meth:`MeteredBatch.cancel` cancels this runner's open batches and records
them as cancelled (requests not run: ``not_processed``, no charge; no retry is planned). One process per ledger
at a time.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from study_common.cutter_io import ContractError, canonical_json
from .client import CHAT_ENDPOINT, COST_STATUS, chat_generation_status, read_chat_usage, read_usage
from study_common.llm.errors import ALLOWED_CODES, BudgetExceeded, ProviderError, sanitize_provider_failure
from study_common.llm.ledger import LOOKUP_CHUNK, request_key, request_outline
from study_common.llm.pricing import (PRICE_CHECKED, PRICE_SOURCE, batch_price, dollars, embedding_reservation, generation_reservation,
                      input_token_bound)

ENDPOINTS = {"chat": CHAT_ENDPOINT, "embedding": "/v1/embeddings"}
ENDPOINT = ENDPOINTS["chat"]
COMPLETION_WINDOW = "24h"
MAX_REQUESTS_PER_FILE = 5_000  # many smaller batches side by side; the guide allows 50,000
MAX_BYTES_PER_FILE = 190_000_000  # under the guide's 200 MB per input file
QUEUE_TOKEN_LIMIT = 20_000_000  # gpt-6-luna's queue at the lowest tier (Build); set the account's value when known
BYTES_PER_QUEUED_TOKEN = 3  # queued tokens estimated from a request line's bytes (English text: about 4 per token)
UNPROCESSED_RETRIES = 1  # requests the provider did not run: once more, in a later batch
RETRY_LABEL = "batch-retry"
POLL_INITIAL_SECONDS = 10  # 10 s, then x1.5 up to 120 s
POLL_MAX_SECONDS = 120
METADATA_KEY = "belegwerk_ledger_batch"
CUSTOM_ID_CHARACTERS = 32  # the first 128 bits of the request key
TERMINAL_STATUSES = ("completed", "failed", "expired", "cancelled")
QUEUE_LIMIT_CODE = "token_limit_exceeded"
CONSECUTIVE_CALL_FAILURES = 5  # one provider call (upload, create, retrieve, download, list) failing this often stops the stage
OPEN_STATES = ("reserved", "uploaded", "creating", "submitted")
MAX_TOP_LOGPROBS = 5  # gpt-6-luna on Chat Completions refuses more with HTTP 400 (direct test)
BATCH_CODES = ALLOWED_CODES | {"batch_expired", "batch_cancelled", QUEUE_LIMIT_CODE, "server_error", "internal_error",
                               "invalid_request", "invalid_file_format", "duplicate_custom_id", "too_many_requests",
                               "empty_file", "model_not_found", "invalid_url", "invalid_method", "mismatched_model"}
_LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}")
_REQUEST_FILE = re.compile(r"requests-[0-9a-f]{12}\.jsonl")
_PROVIDER_BATCH_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")


class BatchesPending(ProviderError):
    """The wait ended with batches still at the provider; run again with the same ledger to collect them."""

    def __init__(self, batches):
        self.batches = batches
        super().__init__("Batches are still running; run the stage again with the same ledger to collect them",
                         {"pending_batches": batches})


def default_work_directory(ledger_path):
    path = Path(ledger_path)
    return path.parent / f"{path.name}.batches"


def compose_label(base, suffix):
    return f"{base}.{suffix}" if base else suffix


def _field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


@dataclass
class PlannedFile:
    """A request file written in the work directory, not yet reserved in the ledger."""
    path: Path
    retry_round: int
    handle: object = None
    requests: int = 0
    bytes: int = 0
    tokens: int = 0
    reserved_nanodollars: int = 0
    custom_ids: set = field(default_factory=set)


class MeteredBatch:
    """One stage's generations (``kind="chat"``) or embeddings (``kind="embedding"``) through OpenAI's Batch
    API, reserved and settled on the metered client's ledger."""

    def __init__(self, metered, *, stage, kind="chat", validate_messages=None, max_output_tokens=1024, temperature=None,
                 attempt_label=None, work_directory=None, poll_initial_seconds=POLL_INITIAL_SECONDS,
                 poll_max_seconds=POLL_MAX_SECONDS, wait_seconds=None,
                 max_requests_per_file=MAX_REQUESTS_PER_FILE, max_bytes_per_file=MAX_BYTES_PER_FILE,
                 queue_token_limit=QUEUE_TOKEN_LIMIT, retries=UNPROCESSED_RETRIES, sleep=time.sleep,
                 clock=time.monotonic, send_new=True, top_logprobs=None, keep_outputs=False,
                 max_batches_in_flight=None, delete_provider_files=False):
        """``send_new=False``: collect only. The ledger's submitted batches of this stage are waited for and
        collected; nothing is submitted: requests the ledger does not hold, and those the provider did not run, are
        left to the caller (no retry batch), and local batches never created at the provider (reserved, uploaded,
        or refused for the queue limit) are given up without a charge (``not_processed``).

        ``top_logprobs`` (chat only; None, the default, or 1 to :data:`MAX_TOP_LOGPROBS`): ask for the
        log-probabilities of each output token and that many alternatives; they are kept in the provider's output
        files only, so ``top_logprobs`` requires ``keep_outputs`` (module docstring).
        ``keep_outputs``: keep each collected batch's request, output and error files unchanged in the work
        directory. ``max_batches_in_flight`` (None: no limit but the queue and the ledger): at most this many
        batches at the provider at once. ``delete_provider_files`` (off by default; needs ``keep_outputs``): once a
        batch's files are kept locally and the batch is settled, its request, output and error files are deleted at
        the provider (module docstring). ``retries``: how often a request the provider did not run is sent again."""
        if max_batches_in_flight is not None and (type(max_batches_in_flight) is not int or max_batches_in_flight < 1):
            raise ContractError("max_batches_in_flight must be a whole number of at least 1")
        if type(delete_provider_files) is not bool or (delete_provider_files and not keep_outputs):
            raise ContractError("delete_provider_files is True or False, and True needs keep_outputs: "
                                "the files are deleted at the provider only once they are kept locally")
        if metered.anthropic:
            raise ContractError("The batch path is OpenAI's Batch API; Anthropic models run synchronously")
        if kind not in ENDPOINTS or not isinstance(stage, str) or not stage:
            raise ContractError("A batch needs a stage and a kind (chat or embedding)")
        if top_logprobs is not None and (kind != "chat" or type(top_logprobs) is not int
                                         or not 1 <= top_logprobs <= MAX_TOP_LOGPROBS):
            raise ContractError(f"top_logprobs is for chat batches only, a whole number from 1 to {MAX_TOP_LOGPROBS}")
        if top_logprobs is not None and not keep_outputs:
            raise ContractError("top_logprobs needs keep_outputs: the log-probabilities are kept in the provider's "
                                "output files only")
        if kind == "chat" and (metered.endpoint != CHAT_ENDPOINT or not callable(validate_messages)):
            raise ContractError("Batch generations need a Chat Completions client (endpoint /v1/chat/completions), "
                                "the request a synchronous answer sends too, and an explicit message validator")
        if (min(max_requests_per_file, max_bytes_per_file, queue_token_limit) <= 0 or retries < 0
                or not 0 <= poll_initial_seconds <= poll_max_seconds):
            raise ContractError("Batch limits must be positive")
        label = metered.attempt_label if attempt_label is None else attempt_label
        if not isinstance(label, str) or (label and not _LABEL.fullmatch(label)):
            raise ContractError("An operator attempt label must be a short speaking label without spaces")
        self.metered, self.ledger, self.stage, self.kind = metered, metered.ledger, stage, kind
        self.endpoint = ENDPOINTS[kind]
        self.price = batch_price(metered.price) if kind == "chat" else None
        self.validate_messages, self.max_output_tokens, self.temperature = validate_messages, max_output_tokens, temperature
        self.top_logprobs = top_logprobs
        self.keep_outputs, self.max_batches_in_flight = bool(keep_outputs), max_batches_in_flight
        self.delete_provider_files, self.undeleted_files = delete_provider_files, []
        self.labels = [label] + [compose_label(label, f"{RETRY_LABEL}-{n}") for n in range(1, retries + 1)]
        self.work_directory = Path(work_directory) if work_directory else default_work_directory(self.ledger.path)
        self.poll_initial_seconds, self.poll_max_seconds = poll_initial_seconds, poll_max_seconds
        self.wait_seconds = wait_seconds
        self.send_new = send_new
        self.plan_retries = send_new
        self.max_requests_per_file, self.max_bytes_per_file = max_requests_per_file, max_bytes_per_file
        self.queue_token_limit = queue_token_limit
        self.sleep, self.clock = sleep, clock
        self.counts = Counter()
        self.planned, self._open_files = [], {}
        self.touched = set()
        self.run_started = None
        self.queue_blocked = False
        self._call_failures = Counter()
        self._batch_rows, self._kept_lines = {}, {}
        self._client = None

    # --- requests --------------------------------------------------------------------------------------------

    def _body(self, item):
        """The provider body of one request: messages (chat) or one text (embedding). A chat request with an
        answer format is ``{"messages": [...], "response_format": {...}}`` (:func:`.client.check_response_format`);
        a plain message list gives the body without one."""
        if self.kind == "embedding":
            if not isinstance(item, str) or not item:
                raise ContractError("Embeddings require nonempty exact texts")
            return {"model": self.metered.embedding_model_id, "input": item, "encoding_format": "float"}
        response_format = None
        if isinstance(item, dict):
            if set(item) != {"messages", "response_format"}:
                raise ContractError("A request with an answer format holds exactly messages and response_format")
            item, response_format = item["messages"], item["response_format"]
        _, request, _ = self.metered.build_messages_request(
            item, validate_messages=self.validate_messages, max_output_tokens=self.max_output_tokens,
            temperature=self.temperature, response_format=response_format)
        if self.top_logprobs is not None:  # only then: bodies and keys without it are unaffected
            request = {**request, "logprobs": True, "top_logprobs": self.top_logprobs}
        return request

    def _ledger_request(self, body, label):
        request = {"interface": "openai_batch", "endpoint": self.endpoint, "completion_window": COMPLETION_WINDOW,
                   "provider_request": body}
        return request if not label else {"operator_attempt_label": label, "provider_request": request}

    def _key(self, body, retry_round):
        return request_key(self._ledger_request(body, self.labels[retry_round]))

    def _bounds(self, body):
        """``(input token bound, output token cap, reservation)`` of a batch body, as the client bounds its calls."""
        if self.kind == "embedding":
            bound = input_token_bound(len(body["input"].encode("utf-8")), 1)
            return bound, 0, embedding_reservation(self.metered.embedding_price, bound)
        messages = body["messages"]
        bound = input_token_bound(len(canonical_json(messages).encode("utf-8")), len(messages))
        cap = body["max_completion_tokens"]
        return bound, cap, generation_reservation(self.price, bound, cap)

    def request_keys(self, item):
        """The ledger keys of one request (messages or a text): its first attempt and each retry."""
        body = self._body(item)
        return [self._key(body, retry_round) for retry_round in range(len(self.labels))]

    def request_plan(self, item):
        """``(body, key, reservation in nanodollars)`` of one request's first attempt, computed locally: nothing
        is sent, reserved or written (a caller's dry run compares and adds these)."""
        body = self._body(item)
        return body, self._key(body, 0), self._bounds(body)[2]

    # --- running ---------------------------------------------------------------------------------------------

    def run(self, iterate_messages):
        """Send every distinct request of ``iterate_messages()`` (a callable returning message lists) and wait
        for all of them; returns the run's report. Raises :class:`BatchesPending` after ``wait_seconds``."""
        started = self.clock()
        self.run_started = time.time()
        self.work_directory.mkdir(parents=True, exist_ok=True)
        self._client = self.metered._get_client()  # a missing key stops here, before any reservation
        self._resume()
        self._plan(iterate_messages)
        delay = self.poll_initial_seconds
        while True:
            progressed = self._submit_ready()
            progressed = self._poll() or progressed
            if not self.planned and not self._open_rows():
                break
            if self.wait_seconds is not None and self.clock() - started >= self.wait_seconds:
                raise BatchesPending([row["provider_batch_id"] or f"local:{row['batch_id']}" for row in self._open_rows()]
                                     + [f"unsubmitted:{planned.requests}" for planned in self.planned])
            if progressed:
                delay = self.poll_initial_seconds
            else:
                self.sleep(delay)
                delay = min(self.poll_max_seconds, max(delay * 1.5, 1.0))
        return self.report(self.clock() - started)

    def cancel(self, wait_seconds=900):
        """Cancel this runner's open batches: submitted ones at the provider (settled once they have ended, the
        completed requests charged, the others ``not_processed``), unsent ones locally. No retry is planned.
        Raises :class:`BatchesPending` if a batch is still cancelling after ``wait_seconds``."""
        started = self.clock()
        self.run_started = time.time()
        self.plan_retries = False
        self.work_directory.mkdir(parents=True, exist_ok=True)
        self._client = self.metered._get_client()
        for row in self._open_rows():
            if row["state"] == "creating":
                found = self._find_created(row)
                if found is not None:
                    self._mark_submitted(row, found)
                else:
                    self.ledger.update_batch(row["batch_id"], state="uploaded")
        for row in self._open_rows():
            if row["state"] in ("reserved", "uploaded"):
                self._abandon(row, "BatchCancelled")
            elif row["state"] == "submitted":
                self.touched.add(row["batch_id"])
                if self._call("cancel", lambda: self._client.batches.cancel(row["provider_batch_id"])) is not None:
                    self.counts["batches_cancel_requested"] += 1
        delay = self.poll_initial_seconds
        while self._open_rows():
            if self._poll():
                continue
            if self.clock() - started >= wait_seconds:
                raise BatchesPending([row["provider_batch_id"] for row in self._open_rows()])
            self.sleep(delay)
            delay = min(self.poll_max_seconds, max(delay * 1.5, 1.0))
        return self.report(self.clock() - started)

    def _open_rows(self):
        return [row for row in self.ledger.batches(self.stage, states=OPEN_STATES) if row["label"] in self.labels]

    def _resume(self):
        referenced = {row["file_name"] for row in self.ledger.batches(states=OPEN_STATES)}
        for path in self.work_directory.iterdir():
            if _REQUEST_FILE.fullmatch(path.name) and path.name not in referenced:
                path.unlink()
                self.counts["stale_request_files_deleted"] += 1
        for row in self._open_rows():
            self.counts["batches_resumed"] += 1
            if row["state"] == "creating":
                found = self._find_created(row)
                if found is not None:
                    self.counts["batches_found_after_restart"] += 1
                    self._mark_submitted(row, found)
                else:
                    self.ledger.update_batch(row["batch_id"], state="uploaded")
            elif row["state"] == "reserved" and not (self.work_directory / row["file_name"]).exists():
                self._abandon(row, "BatchInputMissing")
        if not self.send_new:
            self._abandon_unsent()

    def _abandon_unsent(self):
        """Collect only: local batches never created at the provider are not sent; their requests go elsewhere."""
        for row in self._open_rows():
            if row["state"] in ("reserved", "uploaded"):
                self._abandon(row, "LeftForSynchronousRequests")
                self.touched.add(row["batch_id"])

    def _abandon(self, row, reason):
        """A reserved batch that was never sent and cannot be: its requests are not processed (no charge)."""
        requests = self.ledger.batch_requests(row["batch_id"])
        self.ledger.settle_batch(row["batch_id"], [(key, "not_processed", 0, None, {"error_class": reason}) for key in requests])
        self.ledger.update_batch(row["batch_id"], state="abandoned", finished_at=time.time())
        self.counts["batches_abandoned"] += 1
        if self.delete_provider_files:  # uploaded, never run: the request file is the only copy there
            self._delete_provider_files([row.get("input_file_id")])

    def _delete_provider_files(self, file_ids):
        """``delete_provider_files``: delete these files at the provider. A failed deletion is counted and its file
        id listed in the report (``provider_files_not_deleted``), not tried again: the batch stays collected."""
        for file_id in file_ids:
            if not file_id:
                continue
            try:
                self._client.files.delete(file_id)
            except Exception:
                self.counts["provider_file_deletions_failed"] += 1
                self.undeleted_files.append(file_id)
            else:
                self.counts["provider_files_deleted"] += 1

    # --- planning --------------------------------------------------------------------------------------------

    def _plan(self, iterate_messages):
        seen, chunk = set(), []
        for messages in iterate_messages():
            body = self._body(messages)
            key = self._key(body, 0)
            digest = bytes.fromhex(key)
            if digest in seen:
                self.counts["duplicate_requests"] += 1
                continue
            seen.add(digest)
            chunk.append((key, body))
            if len(chunk) >= LOOKUP_CHUNK:
                self._classify(chunk)
                chunk = []
        if chunk:
            self._classify(chunk)
        self._close_planned()

    def _classify(self, chunk):
        """Plan each new request; count the others by their state in the ledger."""
        candidates, retry_round = chunk, 0
        while candidates:
            rows = self.ledger.lookup(self.stage, [key for key, _ in candidates])
            not_processed = []
            for key, body in candidates:
                row = rows.get(key)
                if retry_round == 0:
                    self.counts["requests"] += 1
                if row is None and not self.send_new:
                    self.counts["left_to_caller"] += 1  # collect only: not in a batch, not sent as one
                elif row is None:
                    self._add_planned(key, body, retry_round)
                elif row["status"] == "not_processed":
                    not_processed.append(body)
                elif row["status"] == "succeeded":
                    self.counts["answered_before"] += 1
                elif row["status"] == "reserved" and row["batch_id"] is not None:
                    self.counts["in_open_batches"] += 1
                else:
                    self.counts["failed_before"] += 1
            retry_round += 1
            if retry_round >= len(self.labels):
                self.counts["not_processed_after_retries"] += len(not_processed)
                break
            candidates = [(self._key(body, retry_round), body) for body in not_processed]

    def _add_planned(self, key, body, retry_round):
        custom_id = key[:CUSTOM_ID_CHARACTERS]
        line = (json.dumps({"custom_id": custom_id, "method": "POST", "url": self.endpoint, "body": body},
                           ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        tokens = len(line) // BYTES_PER_QUEUED_TOKEN + 1
        if len(line) > self.max_bytes_per_file or tokens > self.queue_token_limit:
            raise ContractError("One request exceeds the batch file size or the queue limit")
        reservation = self._bounds(body)[2]
        current = self._open_files.get(retry_round)
        if current is not None and (current.requests + 1 > self.max_requests_per_file
                                    or current.bytes + len(line) > self.max_bytes_per_file
                                    or current.tokens + tokens > self.queue_token_limit
                                    or custom_id in current.custom_ids):
            self._close_file(current)
            current = None
        if current is None:
            path = self.work_directory / f"requests-{uuid.uuid4().hex[:12]}.jsonl"
            current = PlannedFile(path, retry_round, handle=path.open("wb"))
            self._open_files[retry_round] = current
        current.handle.write(line)
        current.requests += 1
        current.bytes += len(line)
        current.tokens += tokens
        current.reserved_nanodollars += reservation
        current.custom_ids.add(custom_id)
        self.counts["requests_planned"] += 1

    def _close_file(self, planned):
        planned.handle.close()
        planned.handle, planned.custom_ids = None, set()
        self._open_files.pop(planned.retry_round, None)
        self.planned.append(planned)

    def _close_planned(self):
        for planned in list(self._open_files.values()):
            self._close_file(planned)

    # --- submitting ------------------------------------------------------------------------------------------

    def _reserve(self, planned):
        """Reserve a planned file's requests and record it as a local batch; returns its ledger row."""
        label, entries, outline = self.labels[planned.retry_round], [], None
        with planned.path.open("rb") as stream:
            for line in stream:
                record = json.loads(line)
                key = request_key(self._ledger_request(record["body"], label))
                if key[:CUSTOM_ID_CHARACTERS] != record["custom_id"]:
                    raise ContractError("A planned request file does not match its keys")
                entries.append((key, self._bounds(record["body"])[2]))
                if outline is None:
                    outline = request_outline(self._ledger_request(record["body"], label))
        if self.kind == "embedding":
            constants = {"origin": "provider", "cost_status": COST_STATUS, "price_source": PRICE_SOURCE,
                         "price_checked": PRICE_CHECKED, "interface": "openai_batch_embeddings",
                         "model_id": self.metered.embedding_model_id, "dimensions": self.metered.embedding_dimensions,
                         "operator_attempt_label": label}
        else:
            constants = {"origin": "provider", "cost_status": COST_STATUS, "price_source": self.price.price_source,
                         "price_checked": self.price.price_checked, "interface": "openai_batch_chat_completions",
                         "model_id": self.metered.model_id, "reasoning": self.metered.reasoning,
                         "operator_attempt_label": label}
            if self.top_logprobs is not None:
                constants["top_logprobs"] = self.top_logprobs
        batch_id = self.ledger.reserve_batch(
            {"stage": self.stage, "label": label, "retry_round": planned.retry_round, "request_outline_json": outline,
             "result_constants_json": canonical_json(constants), "file_name": planned.path.name,
             "input_bytes": planned.bytes, "estimated_input_tokens": planned.tokens, "state": "reserved"}, entries)
        self.planned.remove(planned)
        self.counts["requests_reserved"] += len(entries)
        return next(row for row in self.ledger.batches(self.stage, states=("reserved",)) if row["batch_id"] == batch_id)

    def _submit_ready(self):
        if not self.send_new:  # a batch refused for the queue limit is back in "uploaded": not sent again
            self._abandon_unsent()
            return False
        rows = self._open_rows()
        active = [row for row in rows if row["state"] in ("submitted", "creating")]
        enqueued = sum(row["estimated_input_tokens"] for row in active)
        progressed = False
        for item in [row for row in rows if row["state"] in ("reserved", "uploaded")] + list(self.planned):
            if self.queue_blocked and active:
                break
            if self.max_batches_in_flight is not None and len(active) >= self.max_batches_in_flight:
                break  # the next batch goes once one has finished (max_batches_in_flight)
            tokens = item.tokens if isinstance(item, PlannedFile) else item["estimated_input_tokens"]
            if active and enqueued + tokens > self.queue_token_limit:
                break
            if isinstance(item, PlannedFile):
                if active and self.ledger.remaining_nanodollars() < item.reserved_nanodollars:
                    break  # wait until a finished batch releases its excess reservation
                row = self._reserve(item)  # with nothing open and no room: BudgetExceeded stops the stage
            else:
                row = item
            if self._send(row):
                active.append(row)
                enqueued += tokens
                progressed = True
                self.queue_blocked = False
        return progressed

    def _tag(self, row):
        return f"{self.ledger.ledger_uid}:{row['batch_id']}:{row['submissions']}"

    def _send(self, row):
        """Upload (once) and create the provider batch; True when it is submitted."""
        self.touched.add(row["batch_id"])
        if row["state"] == "reserved":
            path = self.work_directory / row["file_name"]
            with path.open("rb") as stream:
                uploaded = self._call("upload", lambda: self._client.files.create(file=(path.name, stream), purpose="batch"))
            if uploaded is None:
                return False
            row.update(state="uploaded", input_file_id=_field(uploaded, "id"))
            self.ledger.update_batch(row["batch_id"], state="uploaded", input_file_id=row["input_file_id"])
        row["submissions"] += 1
        self.ledger.update_batch(row["batch_id"], state="creating", submissions=row["submissions"])
        tag = self._tag(row)
        created = self._call("create", lambda: self._client.batches.create(
            input_file_id=row["input_file_id"], endpoint=self.endpoint, completion_window=COMPLETION_WINDOW,
            metadata={METADATA_KEY: tag}))
        if created is None:  # the batch may exist: look before anything is created again
            created = self._find_created(row)
        if created is None:
            self.ledger.update_batch(row["batch_id"], state="uploaded")
            return False
        self._mark_submitted(row, created)
        return True

    def _mark_submitted(self, row, batch):
        row.update(state="submitted", provider_batch_id=_field(batch, "id"), provider_status=_field(batch, "status"))
        self.ledger.update_batch(row["batch_id"], state="submitted", provider_batch_id=row["provider_batch_id"],
                                 provider_status=row["provider_status"], submitted_at=time.time())
        self.touched.add(row["batch_id"])
        self.counts["batches_submitted"] += 1

    def _find_created(self, row):
        """The provider batch carrying this local batch's current tag, if its creation reached the provider."""
        tag, oldest = self._tag(row), row["created_at"] - 3600
        try:
            for batch in self._client.batches.list(limit=100):
                if (_field(batch, "created_at") or 0) < oldest:
                    break
                if (_field(batch, "metadata") or {}).get(METADATA_KEY) == tag:
                    return batch
        except Exception as error:
            raise ProviderError("Could not list the provider's batches to look for one created before a failure; "
                                "nothing is created again", sanitize_provider_failure(error)) from None
        return None

    def _call(self, name, call):
        """One provider call; a failure returns None (the loop tries again) until it fails too often in a row."""
        try:
            value = call()
        except Exception as error:
            self._call_failures[name] += 1
            self.counts[f"provider_call_failures_{name}"] += 1
            if self._call_failures[name] >= CONSECUTIVE_CALL_FAILURES:
                raise ProviderError(f"The batch {name} call failed {CONSECUTIVE_CALL_FAILURES} times in a row",
                                    sanitize_provider_failure(error)) from None
            return None
        self._call_failures[name] = 0
        return value

    # --- collecting ------------------------------------------------------------------------------------------

    def _poll(self):
        progressed = False
        for row in self._open_rows():
            if row["state"] != "submitted":
                continue
            batch = self._call("retrieve", lambda: self._client.batches.retrieve(row["provider_batch_id"]))
            if batch is None:
                continue
            status = _field(batch, "status")
            if status != row["provider_status"]:
                self.ledger.update_batch(row["batch_id"], provider_status=status)
            if status in TERMINAL_STATUSES:
                progressed = self._collect(row, batch) or progressed
        return progressed

    def _download(self, file_id):
        """The bytes of a provider file (b"" without a file); None when the download failed."""
        if not file_id:
            return b""
        content = self._call("download", lambda: self._client.files.content(file_id))
        if content is None:
            return None
        return content.read() if hasattr(content, "read") else content.content

    @staticmethod
    def _json_lines(data):
        return [json.loads(line) for line in data.splitlines() if line.strip()]

    def _raw_name(self, provider_batch_id, batch_id):
        """The stem of a kept batch's files: the provider's batch id (else the local one)."""
        if isinstance(provider_batch_id, str) and _PROVIDER_BATCH_ID.fullmatch(provider_batch_id):
            return provider_batch_id
        return f"local-batch-{batch_id}"

    def _keep_files(self, row, batch, output_data, error_data):
        """``keep_outputs``: the request file as sent and the provider's files byte for byte, each written whole."""
        stem = self.work_directory / self._raw_name(row["provider_batch_id"], row["batch_id"])
        request_file = self.work_directory / row["file_name"]
        if request_file.exists():
            shutil.copyfile(request_file, f"{stem}.input.jsonl.part")
            os.replace(f"{stem}.input.jsonl.part", f"{stem}.input.jsonl")
        for name, file_id, data in (("output", _field(batch, "output_file_id"), output_data),
                                    ("errors", _field(batch, "error_file_id"), error_data)):
            if file_id:
                Path(f"{stem}.{name}.jsonl.part").write_bytes(data)
                os.replace(f"{stem}.{name}.jsonl.part", f"{stem}.{name}.jsonl")
        self.counts["batch_files_kept"] += 1

    @staticmethod
    def _batch_codes(batch):
        errors = _field(_field(batch, "errors"), "data") or []
        return sorted({code if code in BATCH_CODES else "other" for code in (_field(error, "code") for error in errors)
                       if isinstance(code, str)})

    @staticmethod
    def _provider_summary(batch):
        counts = _field(batch, "request_counts")
        usage = _field(batch, "usage")
        summary = {name: _field(batch, name) for name in ("created_at", "in_progress_at", "finalizing_at", "completed_at",
                                                          "expired_at", "failed_at", "cancelled_at")
                   if type(_field(batch, name)) is int}
        summary["request_counts"] = {name: _field(counts, name) for name in ("total", "completed", "failed")
                                     if type(_field(counts, name)) is int}
        if usage is not None:
            summary["usage"] = {name: _field(usage, name) for name in ("input_tokens", "output_tokens", "total_tokens")
                                if type(_field(usage, name)) is int}
        summary["error_codes"] = MeteredBatch._batch_codes(batch)
        return summary

    def _collect(self, row, batch):
        status, summary = _field(batch, "status"), self._provider_summary(batch)
        if status == "failed" and QUEUE_LIMIT_CODE in summary["error_codes"]:
            self.ledger.update_batch(row["batch_id"], state="uploaded", provider_batch_id=None, provider_status=status,
                                     failure_json=canonical_json({"queue_limit_refusals": row["submissions"], "last": summary}))
            self.counts["queue_limit_refusals"] += 1
            self.queue_blocked = True
            return False
        output_data = self._download(_field(batch, "output_file_id"))
        error_data = self._download(_field(batch, "error_file_id"))
        if output_data is None or error_data is None:
            return False  # downloaded at the next poll
        if self.keep_outputs:  # before settling: a crash in between collects the batch again
            self._keep_files(row, batch, output_data, error_data)
        outputs, errors = self._json_lines(output_data), self._json_lines(error_data)
        requests = self.ledger.batch_requests(row["batch_id"])
        by_custom_id = {key[:CUSTOM_ID_CHARACTERS]: key for key in requests}
        path = self.work_directory / row["file_name"]
        bounds = self._read_bounds(path, row["label"]) if path.exists() else {}
        outcomes, settled = [], set()
        for line, is_output in [(line, True) for line in outputs] + [(line, False) for line in errors]:
            key = by_custom_id.get(line.get("custom_id"))
            if key is None or key in settled:
                self.counts["unmatched_result_lines"] += 1
                continue
            settled.add(key)
            outcomes.append(self._outcome(key, line, bounds.get(key)) if is_output
                            else (key, "not_processed", 0, None, self._line_failure(line)))
        for key in requests:
            if key not in settled:
                outcomes.append((key, "not_processed", 0, None, {"error_class": "BatchRequestNotRun", "code": f"batch_{status}"}))
        exceeded = self.ledger.settle_batch(row["batch_id"], outcomes)
        missed = Counter(outcome[1] for outcome in outcomes)
        self.counts["requests_succeeded"] += missed["succeeded"]
        self.counts["requests_not_processed"] += missed["not_processed"]
        self.counts["requests_failed"] += missed["failed_or_unknown_usage"] + missed["reservation_bound_exceeded"]
        not_processed = {outcome[0] for outcome in outcomes if outcome[1] == "not_processed"}
        retry_round = row["retry_round"] + 1
        if (self.plan_retries and not_processed and row["label"] == self.labels[row["retry_round"]]
                and retry_round < len(self.labels)):
            if path.exists():
                self._plan_retries(path, row["label"], not_processed, retry_round)
            else:
                self.counts["retries_left_for_next_run"] += len(not_processed)
        self.ledger.update_batch(row["batch_id"], state="cancelled" if status == "cancelled" else "collected",
                                 provider_status=status, finished_at=time.time(),
                                 output_file_id=_field(batch, "output_file_id"), error_file_id=_field(batch, "error_file_id"),
                                 provider_json=canonical_json(summary))
        if self.delete_provider_files:  # kept locally (keep_outputs) and settled above
            self._delete_provider_files([row.get("input_file_id"), _field(batch, "output_file_id"),
                                         _field(batch, "error_file_id")])
        if path.exists():
            path.unlink()
        self.touched.add(row["batch_id"])
        self.counts["batches_collected"] += 1
        self.queue_blocked = False
        if exceeded:
            raise BudgetExceeded("Provider usage exceeded the conservative bound; stop all API execution")
        return True

    def _read_bounds(self, path, label):
        bounds = {}
        with path.open("rb") as stream:
            for line in stream:
                body = json.loads(line)["body"]
                bounds[request_key(self._ledger_request(body, label))] = self._bounds(body)[:2]
        return bounds

    def _plan_retries(self, path, label, keys, retry_round):
        bodies = []
        with path.open("rb") as stream:
            for line in stream:
                body = json.loads(line)["body"]
                if request_key(self._ledger_request(body, label)) in keys:
                    bodies.append(body)
        keyed = [(self._key(body, retry_round), body) for body in bodies]
        known = self.ledger.lookup(self.stage, [key for key, _ in keyed])
        for key, body in keyed:
            if key not in known:
                self._add_planned(key, body, retry_round)
                self.counts["requests_retried"] += 1
        self._close_planned()

    def _outcome(self, key, line, bounds):
        response = line.get("response") or {}
        body = response.get("body")
        if response.get("status_code") != 200 or not isinstance(body, dict):
            return key, "not_processed", 0, None, self._line_failure(line)
        try:
            if self.kind == "embedding":
                usage, cost = read_usage(body, embedding_price=self.metered.embedding_price)
            else:
                usage, cost = read_chat_usage(body, self.price)
        except ProviderError:
            return key, "failed_or_unknown_usage", None, None, {"error_class": "UsageUnavailable"}
        if bounds is not None and (usage["input_tokens"] > bounds[0] or usage["output_tokens"] > bounds[1]):
            return key, "reservation_bound_exceeded", cost, None, {"error_class": "TokenBoundExceeded"}
        if self.kind == "embedding":
            rows = body.get("data")
            vector = rows[0].get("embedding") if isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) else None
            if (not isinstance(vector, list) or len(vector) != self.metered.embedding_dimensions
                    or any(type(value) not in (int, float) or not math.isfinite(value) for value in vector)):
                return key, "failed_or_unknown_usage", None, None, {"error_class": "InvalidEmbedding"}
            return key, "succeeded", cost, {"status": "embedded", "usage": usage, "vector": vector}, None
        text, finish_reason, status = chat_generation_status(body, usage, self.metered.reasoning)
        result = {"status": status, "text": text, "provider_response_status": finish_reason, "usage": usage}
        return key, "succeeded", cost, result, None

    @staticmethod
    def _line_logprobs(line):
        """``choices[0].logprobs`` of a kept output line, raw, as the provider sent it (None when it sent none)."""
        if line is None:
            return None
        body = (json.loads(line).get("response") or {}).get("body")
        choices = body.get("choices") if isinstance(body, dict) else None
        first = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        return first.get("logprobs")

    @staticmethod
    def _line_failure(line):
        response = line.get("response") or {}
        body = response.get("body") if isinstance(response.get("body"), dict) else {}
        code = (line.get("error") or {}).get("code") or (body.get("error") or {}).get("code")
        failure = {"error_class": "BatchRequestNotRun"}
        if type(response.get("status_code")) is int:
            failure["status_code"] = response["status_code"]
        if isinstance(code, str):
            failure["code"] = code if code in BATCH_CODES else "other"
        return failure

    # --- results ---------------------------------------------------------------------------------------------

    def _batch(self, batch_id):
        if batch_id not in self._batch_rows:
            self._batch_rows.update({row["batch_id"]: row for row in self.ledger.batches(self.stage)})
        return self._batch_rows.get(batch_id, {})

    def _kept_line(self, batch, key):
        """``keep_outputs``: the raw text of the provider's output or error line of request ``key`` in ``batch``."""
        if not batch:
            return None
        stem = self._raw_name(batch.get("provider_batch_id"), batch["batch_id"])
        if stem not in self._kept_lines:
            lines = {}
            for name in ("output", "errors"):
                path = self.work_directory / f"{stem}.{name}.jsonl"
                if path.exists():
                    for line in path.read_bytes().splitlines():
                        if line.strip():
                            lines.setdefault(json.loads(line).get("custom_id"), line.decode("utf-8"))
            self._kept_lines[stem] = lines
        return self._kept_lines[stem].get(key[:CUSTOM_ID_CHARACTERS])

    def results(self, messages_list):
        """Per request, in order: ``{"result", "attempts", "failure"}``. ``result`` is the final provider result
        (the synchronous client's fields, ``interface`` ``openai_batch``, plus ``provider_batch_id``; with
        ``top_logprobs`` also ``logprobs``, the answer's raw ``choices[0].logprobs`` read from its kept line, None
        when that line is missing) or None; ``attempts`` are the ledger's attempts (first, then retries; with
        ``keep_outputs`` each with ``line``, the provider's output or error line as raw text, or None); ``failure``
        says why there is no result."""
        chains = [self.request_keys(messages) for messages in messages_list]
        rows = self.ledger.lookup(self.stage, [key for chain in chains for key in chain])
        self._batch_rows, self._kept_lines = {}, {}
        answers = []
        for chain in chains:
            attempts, result, failure = [], None, "not submitted"
            for retry_round, key in enumerate(chain):
                row = rows.get(key)
                if row is None:
                    break
                batch = self._batch(row["batch_id"])
                attempt = {"label": self.labels[retry_round], "mode": "batch",
                           "provider_batch_id": batch.get("provider_batch_id")}
                if self.keep_outputs:  # the provider's line for this attempt, raw (None: none kept)
                    attempt["line"] = self._kept_line(batch, key)
                if row["status"] == "succeeded":
                    cache_hit = self.run_started is None or row["settled_at"] is None or row["settled_at"] < self.run_started
                    charged = dollars(row["charged_nanodollars"])
                    spend = 0.0 if cache_hit else charged
                    attempts.append({**attempt, "status": row["result"]["status"], "cache_hit": cache_hit,
                                     "usage": row["result"]["usage"], "spend_usd": spend})
                    result = {**json.loads(batch["result_constants_json"]), **row["result"], "cache_hit": cache_hit,
                              "token_priced_spend_usd": charged, "incremental_token_priced_spend_usd": spend,
                              "provider_batch_id": batch.get("provider_batch_id")}
                    if self.top_logprobs is not None:  # from the kept output line, the only place they are kept
                        result["logprobs"] = self._line_logprobs(attempt["line"])
                    failure = None
                    break
                code = (row["failure"] or {}).get("code") or (row["failure"] or {}).get("error_class")
                failure = f"batch request {row['status']}" + (f" ({code})" if code else "")
                attempts.append({**attempt, "status": "provider_error", "error": failure})
                if row["status"] != "not_processed":
                    break
            answers.append({"result": result, "attempts": attempts, "failure": failure})
        return answers

    # --- report ----------------------------------------------------------------------------------------------

    def report(self, wall_seconds=None):
        """Batches touched in this run, their turnaround and spend at batch prices, and the run's counts."""
        rows = [row for row in self.ledger.batches(self.stage) if row["batch_id"] in self.touched]
        totals = self.ledger.batch_totals([row["batch_id"] for row in rows])
        batches = []
        for row in rows:
            provider = json.loads(row["provider_json"]) if row["provider_json"] else {}
            turnaround = (provider["completed_at"] - provider["created_at"]
                          if "completed_at" in provider and "created_at" in provider else None)
            batches.append({"provider_batch_id": row["provider_batch_id"], "local_batch_id": row["batch_id"],
                            "label": row["label"], "state": row["state"], "provider_status": row["provider_status"],
                            "requests": row["request_count"], "input_bytes": row["input_bytes"],
                            "estimated_input_tokens": row["estimated_input_tokens"],
                            "reserved_usd": dollars(row["reserved_nanodollars"]), "turnaround_seconds": turnaround,
                            "request_counts": provider.get("request_counts"), "provider_usage": provider.get("usage"),
                            **totals.get(row["batch_id"], {})})
        if self.kind == "embedding":
            model, price = self.metered.embedding_model_id, {
                "input_usd_per_million": self.metered.embedding_price.rate / 1000, "source": PRICE_SOURCE,
                "checked": PRICE_CHECKED, "note": "Standard rate: no batch price is listed for this model"}
        else:
            model, price = self.metered.model_id, {
                "input_usd_per_million": self.price.input_rate / 1000,
                "cached_input_usd_per_million": self.price.cached_input_rate / 1000,
                "output_usd_per_million": self.price.output_rate / 1000,
                "source": self.price.price_source, "checked": self.price.price_checked}
        return {"endpoint": self.endpoint, "completion_window": COMPLETION_WINDOW, "model": model, "price": price,
                "limits": {"requests_per_file": self.max_requests_per_file, "bytes_per_file": self.max_bytes_per_file,
                           "queue_tokens": self.queue_token_limit, "unprocessed_retries": len(self.labels) - 1,
                           **({} if self.max_batches_in_flight is None
                              else {"batches_in_flight": self.max_batches_in_flight})},
                "wall_seconds": None if wall_seconds is None else round(wall_seconds, 3),
                "spend_usd": round(sum(batch.get("charged_usd", 0.0) for batch in batches), 9),
                "counts": dict(self.counts), "batches": batches,
                **({"provider_files_not_deleted": list(self.undeleted_files)} if self.delete_provider_files else {})}


EMBEDDING_STAGE = "embedding_batch"


def embed_texts_in_batches(ledger, texts, *, embedding_model_id="text-embedding-3-small", stage=EMBEDDING_STAGE,
                           credential_file=None, client=None, **options):
    """Vectors of ``texts`` (in order) through the Batch API's ``/v1/embeddings``, metered on ``ledger`` (a
    :class:`.ledger.BudgetLedger`): ``{"vectors", "failures", "report"}``. ``vectors`` holds one sequence of
    32-bit floats (``array('f')``) per text, or None; ``failures`` maps the index of a text without a vector to
    the reason. Identical texts are sent once, texts embedded before on the same ledger and stage not again.
    ``options`` are :class:`MeteredBatch` settings (``wait_seconds``, ``work_directory``, file and queue limits);
    ``client`` stands in for the OpenAI SDK client (tests)."""
    from .client import MeteredClient

    texts = list(texts)
    metered = MeteredClient(ledger, client=client, credential_file=credential_file, embedding_model_id=embedding_model_id)
    job = MeteredBatch(metered, stage=stage, kind="embedding", **options)
    report = job.run(lambda: texts)
    vectors, failures = [], {}
    for index, record in enumerate(job.results(texts)):
        vectors.append(record["result"]["vector"] if record["result"] is not None else None)
        if record["result"] is None:
            failures[index] = record["failure"]
    return {"vectors": vectors, "failures": failures, "report": report}


__all__ = ["BYTES_PER_QUEUED_TOKEN", "BatchesPending", "COMPLETION_WINDOW", "ENDPOINT", "ENDPOINTS", "MAX_BYTES_PER_FILE",
           "MAX_REQUESTS_PER_FILE", "MAX_TOP_LOGPROBS", "MeteredBatch", "POLL_INITIAL_SECONDS", "POLL_MAX_SECONDS",
           "QUEUE_TOKEN_LIMIT", "UNPROCESSED_RETRIES", "default_work_directory", "embed_texts_in_batches"]
