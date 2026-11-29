"""Answer retries over the Batch API: the calling study decides which answers are usable, unusable ones go again.

The rule is the caller's: ``check`` judges each
answer, ``max_retries`` says how often an unusable answer's request is sent again. This module only runs the rounds.

Round 0 sends every request through :class:`.batch.MeteredBatch` and waits for all of them. ``check(item, result)``
judges each answer and returns ``(True, value)`` for a usable answer (``value``: whatever the caller keeps, e.g. the
decoded or repaired answer) or ``(False, reason)``. Round k (1 to ``max_retries``) sends the requests whose last
answer was unusable again, with the identical body, under the operator label ``<label>.answer-retry-k``: the ledger
keys each round apart, the provider receives the same request. A request the provider did not run, after the batch
runner's own resends (``retries``), stands as a provider failure; it is not sent again here and ``check`` never sees
it. The resends of requests the provider did not run and the answer retries are separate counts.

Every attempt is kept: per request ``{"status", "value", "attempts"}``, ``status`` ``usable``, ``unusable`` (the
last allowed attempt was unusable too) or ``provider_failure``; each attempt ``{"round", "label", "result",
"provider_attempts", "provider_failure", "value", "failure"}``, ``result`` being the batch runner's result (its
``text`` the answer as the provider gave it). Running again with the same ledger and work directory sends nothing
twice: answered requests come from the ledger, the same checks give the same rounds, open batches are collected.
:class:`.batch.BatchesPending` from a round passes through to the caller.
"""

from __future__ import annotations

from study_common.cutter_io import ContractError

from .batch import MeteredBatch, compose_label

ANSWER_RETRY_LABEL = "answer-retry"


def round_label(base, round_number):
    """The operator label of an answer round: the base label, then ``<base>.answer-retry-k``."""
    return base if round_number == 0 else compose_label(base, f"{ANSWER_RETRY_LABEL}-{round_number}")


def run_with_answer_retries(metered, items, *, stage, check, max_retries, attempt_label=None, **batch_options):
    """Send ``items`` (chat requests as :meth:`.batch.MeteredBatch.run` takes them) in rounds until every answer is
    usable or has had ``1 + max_retries`` attempts; ``{"answers": [...] in the order of items, "reports": [one batch
    report per round]}``. ``batch_options`` are :class:`.batch.MeteredBatch` settings (validator, output cap, resends,
    kept files, deletion at the provider, ...), the same for every round."""
    items = list(items)
    if type(max_retries) is not int or max_retries < 0:
        raise ContractError("max_retries must be a whole number of at least 0")
    if not callable(check):
        raise ContractError("Answer retries need a check of each answer")
    if batch_options.get("kind", "chat") != "chat":
        raise ContractError("Answer retries are for chat requests")
    base = metered.attempt_label if attempt_label is None else attempt_label
    answers = [{"status": None, "value": None, "attempts": []} for _ in items]
    pending, reports = list(range(len(items))), []
    for round_number in range(max_retries + 1):
        if not pending:
            break
        label = round_label(base, round_number)
        batch = MeteredBatch(metered, stage=stage, attempt_label=label, **batch_options)
        round_items = [items[index] for index in pending]
        reports.append(batch.run(lambda: round_items))
        unusable = []
        for index, record in zip(pending, batch.results(round_items), strict=True):
            attempt = {"round": round_number, "label": label, "result": record["result"],
                       "provider_attempts": record["attempts"], "provider_failure": record["failure"],
                       "value": None, "failure": None}
            answer = answers[index]
            answer["attempts"].append(attempt)
            if record["result"] is None:
                answer["status"] = "provider_failure"
                continue
            verdict = check(items[index], record["result"])
            if not isinstance(verdict, tuple) or len(verdict) != 2 or type(verdict[0]) is not bool:
                raise ContractError("check must return (True, value) or (False, reason)")
            usable, detail = verdict
            if usable:
                attempt["value"] = detail
                answer.update(status="usable", value=detail)
            else:
                attempt["failure"] = detail
                answer["status"] = "unusable"
                unusable.append(index)
        pending = unusable
    return {"answers": answers, "reports": reports}
