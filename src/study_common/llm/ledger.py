"""SQLite spend ledger: reservations survive crashes and serialize concurrent processes.

All paid stages of one experiment use the same ledger file. Unknown outcomes
consume their entire reservation permanently; a synchronous request the provider refused with an HTTP 4xx
answer is settled ``not_processed`` with no charge (:meth:`BudgetLedger.settle_not_processed`).
Nothing here retries: a request recorded without a success is never sent
again under the same key (:class:`.errors.RequestAlreadyAttempted` names its recorded status and failure).

Keys and size (schema 2). A request is found by ``request_key``, the SHA-256 of its
canonical JSON (hex in this interface, the 32 bytes in the table), unique per stage; the request text is not kept, so a run of two million requests does not
store every prompt twice (once in the table, once in a unique index). ``request_json`` holds the request's
outline (every string longer than :data:`OUTLINE_STRING_LIMIT` characters replaced by its length) for a
synchronous request; a batch request leaves it empty, its outline is kept once on its batch
(``provider_batches``), and its result goes into ``provider_results`` (status, text, usage in columns, an
embedding as 32-bit floats,
written once in request order, so request rows do not grow when settled; the batch path adds the batch's
constant fields and the charge back). A ledger of schema 1 (unique full request text) is rebuilt when first
opened by this code: its rows keep their text and get their keys. Code older than schema 2 must not write to
a ledger afterwards.

Batch requests (:mod:`.batch`) are reserved a whole file at a time with :meth:`BudgetLedger.reserve_batch`
and settled with :meth:`BudgetLedger.settle_batch`. A request the provider reports as not run (expired,
cancelled, refused before it ran) is settled as ``not_processed`` with no charge: the Batch API charges only
completed requests.
"""

from __future__ import annotations

import hashlib
import json
from array import array
import sqlite3
import time
import uuid
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path

from study_common.cutter_io import ContractError, canonical_json
from study_common.llm.errors import BudgetExceeded, RequestAlreadyAttempted
from study_common.llm.pricing import NANODOLLARS_PER_USD, dollars

SCHEMA_VERSION = 3
OUTLINE_STRING_LIMIT = 200
LOOKUP_CHUNK = 500  # keys per SELECT ... IN (...)
REQUEST_COLUMNS = ("request_id INTEGER PRIMARY KEY, stage TEXT NOT NULL, request_json TEXT NOT NULL, "
                   "reserved_nanodollars INTEGER NOT NULL, charged_nanodollars INTEGER NOT NULL, status TEXT NOT NULL, "
                   "result_json TEXT, created_at REAL NOT NULL, failure_json TEXT, request_key BLOB NOT NULL, "
                   "batch_id INTEGER")
RESULT_COLUMNS = ("request_id INTEGER PRIMARY KEY, settled_at REAL NOT NULL, status TEXT NOT NULL, "
                  "provider_response_status TEXT, text TEXT, input_tokens INTEGER NOT NULL, "
                  "cached_input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, "
                  "reasoning_output_tokens INTEGER NOT NULL, vector BLOB")
USAGE_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
BATCH_COLUMNS = ("batch_id INTEGER PRIMARY KEY, stage TEXT NOT NULL, label TEXT NOT NULL, retry_round INTEGER NOT NULL, "
                 "request_outline_json TEXT NOT NULL, result_constants_json TEXT NOT NULL, file_name TEXT NOT NULL, "
                 "request_count INTEGER NOT NULL, input_bytes INTEGER NOT NULL, estimated_input_tokens INTEGER NOT NULL, "
                 "reserved_nanodollars INTEGER NOT NULL, state TEXT NOT NULL, input_file_id TEXT, provider_batch_id TEXT, "
                 "provider_status TEXT, output_file_id TEXT, error_file_id TEXT, submissions INTEGER NOT NULL DEFAULT 0, "
                 "provider_json TEXT, failure_json TEXT, created_at REAL NOT NULL, submitted_at REAL, finished_at REAL")
BATCH_FIELDS = ("stage", "label", "retry_round", "request_outline_json", "result_constants_json", "file_name",
                "request_count", "input_bytes", "estimated_input_tokens", "reserved_nanodollars", "state", "input_file_id",
                "provider_batch_id", "provider_status", "output_file_id", "error_file_id", "submissions", "provider_json",
                "failure_json", "created_at", "submitted_at", "finished_at")
SETTLED_STATUSES = ("succeeded", "not_processed", "failed_or_unknown_usage", "reservation_bound_exceeded")


def read_nanodollars(value):
    try:
        amount = Decimal(str(value)) * NANODOLLARS_PER_USD
        if not amount.is_finite() or amount <= 0 or amount != amount.to_integral_value():
            raise ValueError
        return int(amount)
    except (InvalidOperation, ValueError, TypeError):
        raise ContractError("Budget must be a positive exact USD amount") from None


def request_key(request):
    """The SHA-256 (hex) of the canonical JSON of a request: its identity in the ledger."""
    return hashlib.sha256(canonical_json(request).encode("utf-8")).hexdigest()


def request_outline(request):
    """The canonical JSON of a request with every string longer than OUTLINE_STRING_LIMIT replaced by its length."""
    def shorten(value):
        if isinstance(value, str):
            return value if len(value) <= OUTLINE_STRING_LIMIT else {"characters": len(value)}
        if isinstance(value, dict):
            return {key: shorten(item) for key, item in value.items()}
        if isinstance(value, list):
            return [shorten(item) for item in value]
        return value
    return canonical_json(shorten(request))


def already_attempted(status, failure_json):
    """The refusal to send a request the ledger holds without a success, naming its recorded status and failure."""
    return RequestAlreadyAttempted(
        "This exact request is pending or had an unknown/failed outcome; it will not be retried",
        {"recorded_status": status, "recorded_failure": json.loads(failure_json) if failure_json else None})


def _chunks(values, size=LOOKUP_CHUNK):
    values = list(values)
    for start in range(0, len(values), size):
        yield values[start:start + size]


class BudgetLedger:
    def __init__(self, path, limit_usd="1.00", *, hard_ceiling_usd=None):
        """``hard_ceiling_usd`` is the operator's authorization for this experiment."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.limit_nanodollars = read_nanodollars(limit_usd)
        if hard_ceiling_usd is not None and self.limit_nanodollars > read_nanodollars(hard_ceiling_usd):
            raise ContractError(f"The authorized total API ceiling for this experiment is USD {hard_ceiling_usd}")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("CREATE TABLE IF NOT EXISTS provider_budget (singleton INTEGER PRIMARY KEY CHECK(singleton=1), limit_nanodollars INTEGER NOT NULL)")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 2:  # schema 3 adds embedding vectors to batch results
                connection.execute("ALTER TABLE provider_results ADD COLUMN vector BLOB")
                connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            elif version < SCHEMA_VERSION:
                self._migrate(connection)
            row = connection.execute("SELECT limit_nanodollars FROM provider_budget WHERE singleton=1").fetchone()
            if row is not None and row[0] != self.limit_nanodollars:
                raise ContractError("An existing ledger's spending limit cannot be changed")
            connection.execute("INSERT OR IGNORE INTO provider_budget VALUES (1, ?)", (self.limit_nanodollars,))
            self.ledger_uid = connection.execute("SELECT value FROM ledger_meta WHERE name='ledger_uid'").fetchone()[0]

    @staticmethod
    def _migrate(connection):
        """Create schema 2, or rebuild a schema-1 table (unique full request text) into it, keeping every row."""
        exists = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_requests'").fetchone()
        if exists:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(provider_requests)")}
            connection.execute(f"CREATE TABLE provider_requests_schema2 ({REQUEST_COLUMNS})")
            failure = "failure_json" if "failure_json" in columns else "NULL"
            rows = connection.execute(f"SELECT request_id, stage, request_json, reserved_nanodollars, charged_nanodollars, status, result_json, created_at, {failure} FROM provider_requests").fetchall()
            connection.executemany("INSERT INTO provider_requests_schema2 (request_id, stage, request_json, reserved_nanodollars, charged_nanodollars, status, result_json, created_at, failure_json, request_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                   [(*row, hashlib.sha256(row[2].encode("utf-8")).digest()) for row in rows])
            connection.execute("DROP TABLE provider_requests")
            connection.execute("ALTER TABLE provider_requests_schema2 RENAME TO provider_requests")
        else:
            connection.execute(f"CREATE TABLE provider_requests ({REQUEST_COLUMNS})")
        connection.execute("CREATE UNIQUE INDEX provider_requests_key ON provider_requests(stage, request_key)")
        connection.execute("CREATE INDEX provider_requests_status ON provider_requests(status, charged_nanodollars)")
        connection.execute("CREATE INDEX provider_requests_batch ON provider_requests(batch_id) WHERE batch_id IS NOT NULL")
        connection.execute(f"CREATE TABLE IF NOT EXISTS provider_batches ({BATCH_COLUMNS})")
        connection.execute(f"CREATE TABLE IF NOT EXISTS provider_results ({RESULT_COLUMNS})")
        connection.execute("CREATE TABLE IF NOT EXISTS ledger_meta (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute("INSERT OR IGNORE INTO ledger_meta VALUES ('ledger_uid', ?)", (uuid.uuid4().hex,))
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.execute("PRAGMA busy_timeout=30000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _refuse_when_stopped(connection, additional_nanodollars, limit_nanodollars):
        if connection.execute("SELECT 1 FROM provider_requests WHERE status='reservation_bound_exceeded' LIMIT 1").fetchone():
            raise BudgetExceeded("A provider token bound was exceeded; all further API calls are disabled")
        charged = connection.execute("SELECT COALESCE(SUM(charged_nanodollars), 0) FROM provider_requests").fetchone()[0]
        if charged + additional_nanodollars > limit_nanodollars:
            raise BudgetExceeded("The conservative request reservation would exceed the total API limit")

    def reserve(self, stage, request, maximum_cost_nanodollars):
        if not isinstance(stage, str) or not stage:
            raise ContractError("Every reservation needs a stage")
        if type(maximum_cost_nanodollars) is not int or maximum_cost_nanodollars <= 0:
            raise ContractError("A positive integer reservation is required")
        key = bytes.fromhex(request_key(request))
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM provider_requests WHERE status='reservation_bound_exceeded' LIMIT 1").fetchone():
                raise BudgetExceeded("A provider token bound was exceeded; all further API calls are disabled")
            row = connection.execute("SELECT request_id, status, result_json, failure_json FROM provider_requests WHERE stage=? AND request_key=?", (stage, key)).fetchone()
            if row:
                if row[1] == "succeeded":
                    return {"request_id": row[0], "cache_hit": True, "result": json.loads(row[2])}
                raise already_attempted(row[1], row[3])
            charged = connection.execute("SELECT COALESCE(SUM(charged_nanodollars), 0) FROM provider_requests").fetchone()[0]
            if charged + maximum_cost_nanodollars > self.limit_nanodollars:
                raise BudgetExceeded("The conservative request reservation would exceed the total API limit")
            cursor = connection.execute("INSERT INTO provider_requests (stage,request_json,request_key,reserved_nanodollars,charged_nanodollars,status,created_at) VALUES (?,?,?,?,?,?,?)", (stage, request_outline(request), key, maximum_cost_nanodollars, maximum_cost_nanodollars, "reserved", time.time()))
            return {"request_id": cursor.lastrowid, "cache_hit": False, "reserved_nanodollars": maximum_cost_nanodollars}

    def cached(self, stage, request):
        """Read before client initialization; reserve() remains the atomic gate."""
        with self._connect() as connection:
            row = connection.execute("SELECT request_id,status,result_json,failure_json FROM provider_requests WHERE stage=? AND request_key=?", (stage, bytes.fromhex(request_key(request)))).fetchone()
        if row is None:
            return None
        if row[1] != "succeeded":
            raise already_attempted(row[1], row[3])
        return {"request_id": row[0], "cache_hit": True, "result": json.loads(row[2])}

    def succeed(self, request_id, token_priced_cost_nanodollars, result):
        if type(token_priced_cost_nanodollars) is not int or token_priced_cost_nanodollars < 0:
            raise ContractError("Actual token-priced cost must be a nonnegative integer")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT reserved_nanodollars,status FROM provider_requests WHERE request_id=?", (request_id,)).fetchone()
            if not row or row[1] != "reserved":
                raise ContractError("Only an active reservation can be settled")
            if token_priced_cost_nanodollars > row[0]:
                connection.execute("UPDATE provider_requests SET charged_nanodollars=?,status='reservation_bound_exceeded' WHERE request_id=?", (token_priced_cost_nanodollars, request_id))
                connection.commit()
                raise BudgetExceeded("Provider usage exceeded the conservative bound; stop all API execution")
            connection.execute("UPDATE provider_requests SET charged_nanodollars=?,status='succeeded',result_json=? WHERE request_id=?", (token_priced_cost_nanodollars, canonical_json(result), request_id))

    def fail(self, request_id, diagnostic=None):
        with self._connect() as connection:
            # Keep the entire charge. Reserved requests surviving a crash do too.
            connection.execute("UPDATE provider_requests SET status='failed_or_unknown_usage',failure_json=? WHERE request_id=? AND status='reserved'", (canonical_json(diagnostic) if diagnostic is not None else None, request_id))

    def settle_not_processed(self, request_id, diagnostic=None):
        """A synchronous request the provider refused before running it (an HTTP 4xx answer): no charge, its
        reservation released, as a batch request the provider did not run. The exact request stays recorded, so it
        is not sent again under the same key."""
        with self._connect() as connection:
            connection.execute("UPDATE provider_requests SET status='not_processed',charged_nanodollars=0,failure_json=? WHERE request_id=? AND status='reserved'", (canonical_json(diagnostic) if diagnostic is not None else None, request_id))

    def failures(self):
        """Return fixed-schema diagnostics only, never requests or raw exceptions."""
        with self._connect() as connection:
            rows = connection.execute("SELECT request_id,stage,status,charged_nanodollars,failure_json FROM provider_requests WHERE status != 'succeeded' ORDER BY request_id").fetchall()
        return [{"request_id": row[0], "stage": row[1], "status": row[2],
                 "charged_usd": dollars(row[3]), "diagnostic": json.loads(row[4]) if row[4] else None}
                for row in rows]

    def record_bound_failure(self, request_id, token_priced_cost_nanodollars):
        with self._connect() as connection:
            connection.execute("UPDATE provider_requests SET charged_nanodollars=MAX(reserved_nanodollars,?),status='reservation_bound_exceeded' WHERE request_id=? AND status='reserved'", (token_priced_cost_nanodollars, request_id))

    def snapshot(self):
        with self._connect() as connection:
            rows = connection.execute("SELECT status,COUNT(*),SUM(charged_nanodollars) FROM provider_requests GROUP BY status").fetchall()
        charged = sum(row[2] for row in rows)
        known = sum(row[2] for row in rows if row[0] == "succeeded")  # not_processed requests are charged nothing
        return {"limit_usd": dollars(self.limit_nanodollars), "accounted_usd": dollars(charged),
                "known_token_priced_spend_usd": dollars(known),
                "reserved_or_unknown_usd": dollars(charged - known),
                "remaining_usd": dollars(max(0, self.limit_nanodollars - charged)),
                "requests_by_status": {row[0]: row[1] for row in rows},
                "cost_status": "computed from reported usage at published token rates; not provider billed dollars"}

    def remaining_nanodollars(self):
        with self._connect() as connection:
            charged = connection.execute("SELECT COALESCE(SUM(charged_nanodollars), 0) FROM provider_requests").fetchone()[0]
        return self.limit_nanodollars - charged

    # --- batch requests (:mod:`.batch`) --------------------------------------------------------------------------

    def lookup(self, stage, keys):
        """``{request_key: row}`` of those of ``keys`` the ledger holds for ``stage``; ``result`` is a synchronous
        request's stored result or a batch request's ``provider_results`` row (status, text, usage)."""
        found = {}
        with self._connect() as connection:
            for chunk in _chunks({bytes.fromhex(key) for key in keys}):
                marks = ",".join("?" * len(chunk))
                for row in connection.execute(
                        "SELECT p.request_key,p.request_id,p.status,p.result_json,p.batch_id,p.reserved_nanodollars,"
                        "p.charged_nanodollars,p.failure_json,r.settled_at,r.status,r.provider_response_status,r.text,"
                        "r.input_tokens,r.cached_input_tokens,r.output_tokens,r.reasoning_output_tokens,r.vector "
                        "FROM provider_requests p LEFT JOIN provider_results r ON r.request_id=p.request_id "
                        f"WHERE p.stage=? AND p.request_key IN ({marks})", (stage, *chunk)):
                    result = json.loads(row[3]) if row[3] else None
                    if row[8] is not None:
                        result = {"status": row[9], "provider_response_status": row[10], "text": row[11],
                                  "usage": dict(zip(USAGE_FIELDS, row[12:16]))}
                        if row[16] is not None:
                            vector = array("f")
                            vector.frombytes(row[16])
                            result["vector"] = vector
                    found[row[0].hex()] = {"request_id": row[1], "status": row[2], "result": result, "batch_id": row[4],
                                     "reserved_nanodollars": row[5], "charged_nanodollars": row[6],
                                     "failure": json.loads(row[7]) if row[7] else None, "settled_at": row[8]}
        return found

    def reserve_batch(self, batch, entries):
        """Insert one local batch (``batch``: its fields) and reserve its requests (``entries``: (request_key,
        reserved_nanodollars)) in one transaction; refused as :meth:`reserve` refuses. Returns the batch id."""
        entries = list(entries)
        if not entries or any(type(cost) is not int or cost <= 0 for _, cost in entries):
            raise ContractError("A batch reservation needs requests with positive integer reservations")
        total = sum(cost for _, cost in entries)
        now = time.time()
        fields = {**batch, "reserved_nanodollars": total, "request_count": len(entries), "created_at": now}
        unknown = set(fields) - set(BATCH_FIELDS)
        if unknown:
            raise ContractError(f"Unknown batch fields {sorted(unknown)}")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._refuse_when_stopped(connection, total, self.limit_nanodollars)
            names = sorted(fields)
            cursor = connection.execute(f"INSERT INTO provider_batches ({','.join(names)}) VALUES ({','.join('?' * len(names))})",
                                        [fields[name] for name in names])
            batch_id = cursor.lastrowid
            try:
                connection.executemany("INSERT INTO provider_requests (stage,request_json,request_key,reserved_nanodollars,charged_nanodollars,status,created_at,batch_id) VALUES (?,'',?,?,?,'reserved',?,?)",
                                       [(batch["stage"], bytes.fromhex(key), cost, cost, now, batch_id) for key, cost in entries])
            except sqlite3.IntegrityError:
                raise RequestAlreadyAttempted("A request of this batch is already in the ledger; it will not be sent again") from None
        return batch_id

    def update_batch(self, batch_id, **fields):
        unknown = set(fields) - set(BATCH_FIELDS)
        if unknown or not fields:
            raise ContractError(f"Unknown batch fields {sorted(unknown)}")
        names = sorted(fields)
        with self._connect() as connection:
            connection.execute(f"UPDATE provider_batches SET {','.join(f'{name}=?' for name in names)} WHERE batch_id=?",
                               [fields[name] for name in names] + [batch_id])

    def batches(self, stage=None, states=None):
        """Local batches (all fields plus ``batch_id``), oldest first."""
        query, values = "SELECT batch_id," + ",".join(BATCH_FIELDS) + " FROM provider_batches WHERE 1=1", []
        if stage is not None:
            query, values = query + " AND stage=?", values + [stage]
        if states is not None:
            query += f" AND state IN ({','.join('?' * len(states))})"
            values += list(states)
        with self._connect() as connection:
            rows = connection.execute(query + " ORDER BY batch_id", values).fetchall()
        return [dict(zip(("batch_id",) + BATCH_FIELDS, row)) for row in rows]

    def batch_requests(self, batch_id):
        """``{request_key: (request_id, reserved_nanodollars, status)}`` of one local batch."""
        with self._connect() as connection:
            rows = connection.execute("SELECT request_key,request_id,reserved_nanodollars,status FROM provider_requests WHERE batch_id=?", (batch_id,)).fetchall()
        return {row[0].hex(): tuple(row[1:]) for row in rows}

    def settle_batch(self, batch_id, outcomes):
        """Settle requests of one batch: ``outcomes`` are (request_key, status, cost_nanodollars, result, failure) with
        status ``succeeded`` (cost charged, ``result``: status, text, provider_response_status, usage; above the
        reservation it stops all calls), ``not_processed`` (no charge), ``failed_or_unknown_usage`` (the full
        reservation kept) or ``reservation_bound_exceeded`` (at least the reservation kept). Only reserved requests
        change. Returns the number of bound exceedances."""
        now, exceeded, updates, results = time.time(), 0, [], []
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            reserved = {row[0].hex(): (row[1], row[2]) for row in connection.execute(
                "SELECT request_key,request_id,reserved_nanodollars FROM provider_requests WHERE batch_id=? AND status='reserved'", (batch_id,))}
            for key, status, cost, result, failure in outcomes:
                if key not in reserved:
                    continue
                request_id, reservation = reserved.pop(key)
                failure_json = canonical_json(failure) if failure is not None else None
                if status == "succeeded" and cost > reservation:
                    status, failure_json = "reservation_bound_exceeded", canonical_json({"error_class": "ReservationExceeded"})
                if status == "succeeded":
                    updates.append((cost, status, None, request_id))
                    vector = result.get("vector")
                    results.append((request_id, now, result["status"], result.get("provider_response_status"),
                                    result.get("text"), *(result["usage"].get(name, 0) for name in USAGE_FIELDS),
                                    array("f", vector).tobytes() if vector is not None else None))
                elif status == "not_processed":
                    updates.append((0, status, failure_json, request_id))
                elif status == "failed_or_unknown_usage":
                    updates.append((reservation, status, failure_json, request_id))
                elif status == "reservation_bound_exceeded":
                    exceeded += 1
                    updates.append((max(reservation, cost or 0), status, failure_json, request_id))
                else:
                    raise ContractError(f"Unknown settlement {status!r}")
            connection.executemany("UPDATE provider_requests SET charged_nanodollars=?,status=?,failure_json=? WHERE request_id=?", updates)
            connection.executemany("INSERT INTO provider_results VALUES (?,?,?,?,?,?,?,?,?,?)", sorted(results))
        return exceeded

    def batch_totals(self, batch_ids):
        """``{batch_id: {"requests_by_status", "charged_usd"}}`` of local batches."""
        totals = {}
        with self._connect() as connection:
            for chunk in _chunks(batch_ids):
                marks = ",".join("?" * len(chunk))
                for batch_id, status, count, charged in connection.execute(
                        f"SELECT batch_id,status,COUNT(*),SUM(charged_nanodollars) FROM provider_requests WHERE batch_id IN ({marks}) GROUP BY batch_id,status", chunk):
                    entry = totals.setdefault(batch_id, {"requests_by_status": {}, "charged_usd": 0.0})
                    entry["requests_by_status"][status] = count
                    entry["charged_usd"] = round(entry["charged_usd"] + dollars(charged), 9)
        return totals
