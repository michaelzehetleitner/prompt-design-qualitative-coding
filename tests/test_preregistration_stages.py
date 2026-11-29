"""Controls for the four-dataset pipeline's boundaries between prompts, answers and scores."""
import csv
import gzip
import json

import pytest

from quali_coding.preregistration import stage_answers, stage_prompts, stage_score
from study_common.coder_stage_io import artifact, records, write_record


def test_reference_edit_reuses_identical_requests_and_offline_answers(tmp_path):
    target = {"dataset": "goemotions", "cluster_id": "tree", "target_id": "leaf",
              "text": "An invented target.", "references": {"joy": "Yes", "grief": "No"}}
    questions = [{"id": k, "definition": k, "example": "Invented " + k} for k in target["references"]]
    sample = {"data_origin": "synthetic", "dataset": "goemotions", "targets": [target], "questions": questions}
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps(sample))
    prompts, answers, scores = (tmp_path / s for s in ("requests.gz", "answers.gz", "scores.gz"))
    stage_prompts.render(selected, prompts, 1)
    stage_answers.generate(prompts, answers, 1, "null")
    stage_score.score(selected, prompts, answers, scores)
    original = prompts.read_bytes()
    with gzip.open(scores, "rt") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 64
    for name in target["references"]:
        assert len({r["verdict"] for r in rows if r["question_id"] == name}) == 1
    target["references"]["joy"] = "No"
    selected.write_text(json.dumps(sample))
    stage_prompts.render(selected, prompts, 1)
    assert prompts.read_bytes() == original
    stage_score.score(selected, prompts, answers, scores)
    with gzip.open(scores, "rt") as stream:
        assert all(r["reference"] == "No" for r in csv.DictReader(stream))
    # Preserve the prior complete score artifact if a mixed-origin input is introduced.
    previous_scores = scores.read_bytes()
    sample["data_origin"] = "real"
    selected.write_text(json.dumps(sample))
    with pytest.raises(ValueError, match="origin"):
        stage_score.score(selected, prompts, answers, scores)
    assert scores.read_bytes() == previous_scores


def test_prompt_and_score_stages_follow_the_supplied_grouping_levels(tmp_path):
    from quali_coding.preregistration.study_contract import grouping_levels

    target = {"dataset": "goemotions", "cluster_id": "tree", "target_id": "leaf",
              "text": "An invented target.", "references": {k: "No" for k in "abcde"}}
    questions = [{"id": k, "definition": k, "example": "Invented " + k} for k in target["references"]]
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps({"data_origin": "synthetic", "dataset": "goemotions",
                                    "targets": [target], "questions": questions}))
    prompts, answers, scores = (tmp_path / s for s in ("requests.gz", "answers.gz", "scores.gz"))
    used = {}
    for levels in (None, ["all", "single"]):
        stage_prompts.render(selected, prompts, 1, levels)
        used[levels is None] = [r["condition_id"].rsplit("_", 1)[1] for r in records(prompts)]
        stage_answers.generate(prompts, answers, 1, "null")
        stage_score.score(selected, prompts, answers, scores, grouping_levels=levels)
    # The policy file registers four levels. Five questions give 5, 4, 2 and 1 requests per setting.
    assert grouping_levels() == ("single", "quarters", "halves", "all")
    assert list(dict.fromkeys(used[True])) == list(grouping_levels()) and len(used[True]) == 8 * (5 + 4 + 2 + 1)
    assert list(dict.fromkeys(used[False])) == ["all", "single"] and len(used[False]) == 8 * (1 + 5)
    # Scoring with the full registered list notices the settings that were never requested.
    with pytest.raises(ValueError, match="Missing entire target/condition groups"):
        stage_score.score(selected, prompts, answers, scores)
    previous = prompts.read_bytes()
    with pytest.raises(ValueError, match="No splitting rule is implemented for the grouping level 'thirds'"):
        stage_prompts.render(selected, prompts, 1, ["single", "thirds"])
    assert prompts.read_bytes() == previous
    with pytest.raises(ValueError, match="distinct, nonempty names"):
        stage_prompts.render(selected, prompts, 1, ["single", "single"])


def test_exhausted_bundle_and_recovered_request_survive_scoring(tmp_path, monkeypatch):
    from quali_coding.preregistration.study_contract import FAILED_JUDGMENT

    keys = ("joy", "grief")
    target = {"dataset": "goemotions", "cluster_id": "thread", "target_id": "comment",
              "text": "A fictional comment.", "references": dict(zip(keys, ("Yes", "No")))}
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps({"data_origin": "synthetic", "dataset": "goemotions",
                                    "targets": [target], "questions": [
                                        {"id": k, "definition": k, "example": "Invented " + k} for k in keys]}))
    prompts, answers, scores = (tmp_path / f"{s}.gz" for s in ("prompts", "answers", "scores"))
    stage_prompts.render(selected, prompts, 2)
    requests = list(records(prompts))
    bundle = next(r for r in requests if r["condition_id"].endswith("_all"))
    recovered = requests[0]["id"]
    tries = {}
    simulate = stage_answers.fictional_reply

    def answer(request, seed, scenario):
        key = request["id"]
        tries[key] = tries.get(key, 0) + 1
        if key == bundle["id"] or (key == recovered and tries[key] < 3):
            return {}
        return simulate(request, seed, scenario)

    monkeypatch.setattr(stage_answers, "fictional_reply", answer)
    stage_answers.generate(prompts, answers, 2, "null")
    stage_score.score(selected, prompts, answers, scores)
    with gzip.open(scores, "rt") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 32 * len(keys)
    assert tries[bundle["id"]] == tries[recovered] == 3
    failed = [r for r in rows if r["verdict"] == FAILED_JUDGMENT]
    assert len(failed) == 2
    assert {r["condition_id"] for r in failed} == {bundle["condition_id"]}


def _single_question_study(tmp_path):
    target = {"dataset": "goemotions", "cluster_id": "thread", "target_id": "t",
              "text": "Invented comment.", "references": {"joy": "No"}}
    sample = {"data_origin": "synthetic", "questions": [{"id": "joy", "definition": "Joy.", "example": "Invented."}],
              "targets": [target]}
    selected = tmp_path / "sample.json"
    selected.write_text(json.dumps(sample))
    prompts = tmp_path / "prompts.gz"
    stage_prompts.render(selected, prompts, 1)
    target_request = next(r for r in records(prompts) if "reasoning-1_quote-1_all" in r["condition_id"])
    return selected, prompts, target_request


# Stored answers are keyed by the answer name the model sees; scores by the internal id "joy".
_CORRECTED = {"Joy": {"quote": " Invented comment. ", "reasoning": " My\treasoning.  ", "value": "Yes"}}
_RAW = json.dumps({"JOY": {"Quotation": " Invented comment. ", "Rationale": " My\treasoning.  ", "Answer": " yes "}})


@pytest.mark.parametrize("repair_at", [1, 2, 3])
def test_each_attempt_is_repaired_before_retry_and_scored_with_provenance(tmp_path, monkeypatch, repair_at):
    selected, prompts, target_request = _single_question_study(tmp_path)
    answers, scores = tmp_path / "answers.gz", tmp_path / "scores.gz"
    original = stage_answers.fictional_reply
    calls = []

    def simulate(request, seed, scenario):
        if request["id"] != target_request["id"]:
            return original(request, seed, scenario)
        calls.append(request)
        assert len(calls) <= repair_at, "A repaired request must not be issued again"
        return _RAW if len(calls) == repair_at else "unscorable"

    monkeypatch.setattr(stage_answers, "fictional_reply", simulate)
    stage_answers.generate(prompts, answers, 1, "null")
    assert calls == [target_request] * repair_at
    archived = next(a for a in records(answers) if a["id"] == target_request["id"])
    assert archived["attempts"] == repair_at and archived["response_status"] == "valid"
    assert archived["response"] == _CORRECTED
    assert [a["raw_response"] for a in archived["failed_attempts"]] == ["unscorable"] * (repair_at - 1)
    repair = archived["repair"]
    assert repair["attempt"] == repair_at and repair["raw_response"] == _RAW and repair["reason"]

    def must_use_recorded_repair(*args):
        raise AssertionError("A recorded correction must not be reinterpreted during scoring")

    monkeypatch.setattr(stage_score, "repair_response", must_use_recorded_repair)
    before = answers.read_bytes()
    stage_score.score(selected, prompts, answers, scores)
    with gzip.open(scores, "rt") as stream:
        row, = [r for r in csv.DictReader(stream) if r["repaired_attempt"]]
    assert row["repaired_attempt"] == str(repair_at) and row["repaired_request_id"] == target_request["id"]
    assert json.loads(row["repair_operations"]) == repair["operations"]
    assert json.loads(row["corrected_fields"]) == _CORRECTED["Joy"]
    assert row["verdict"] == "Yes" and row["reference"] == "No" and row["quote_status"] == "verbatim"
    assert stage_answers.generate(prompts, answers, 1, "null")["generated"] == 0
    assert len(calls) == repair_at and answers.read_bytes() == before


@pytest.mark.parametrize("last_valid", [True, False])
def test_legacy_archive_scores_earliest_recoverable_before_any_later_outcome(tmp_path, last_valid):
    selected, prompts, target_request = _single_question_study(tmp_path)
    answers, scores = tmp_path / "archived.gz", tmp_path / "scores.gz"
    with artifact(answers) as out:
        for request in records(prompts):
            record = {"id": request["id"], "data_origin": "synthetic",
                      "response": stage_answers.fictional_reply(request, 1, "null")}
            if request["id"] == target_request["id"]:
                # These earlier records had no per-attempt repair field. Attempt one
                # already determines the answer; later attempts can disagree with it.
                raw = [_RAW, _RAW.replace(" yes ", " no ")]
                terminal = {"Joy": dict(_CORRECTED["Joy"], value="No")} if last_valid else None
                if not last_valid:
                    raw.append("unscorable")
                record.update(attempts=3, response_status="valid" if last_valid else "response_failure",
                              response=terminal, failed_attempts=[
                                  {"attempt": i, "raw_response": value, "reason": "Earlier checker rejected this"}
                                  for i, value in enumerate(raw, 1)])
            write_record(out, record)
    before = answers.read_bytes()
    stage_score.score(selected, prompts, answers, scores)
    with gzip.open(scores, "rt") as stream:
        repaired, = [r for r in csv.DictReader(stream) if r["repaired_attempt"]]
    assert repaired["repaired_attempt"] == "1" and repaired["repaired_request_id"] == target_request["id"]
    assert repaired["verdict"] == "Yes" and json.loads(repaired["corrected_fields"]) == _CORRECTED["Joy"]
    assert "mapped_field_aliases" in json.loads(repaired["repair_operations"])
    assert answers.read_bytes() == before


def test_retry_budget_controls_exhaustion_cache_and_scoring(tmp_path, monkeypatch):
    selected, prompts, target = _single_question_study(tmp_path)
    answers, scores = tmp_path / "answers.gz", tmp_path / "scores.gz"
    provider = stage_answers.fictional_reply
    calls = []

    def simulate(request, seed, scenario):
        if request["id"] == target["id"]:
            calls.append(request["id"])
            return "unscorable"
        return provider(request, seed, scenario)

    monkeypatch.setattr(stage_answers, "fictional_reply", simulate)
    for budget in (0, 1, 4):
        calls.clear()
        counts = stage_answers.generate(prompts, answers, 1, "null", max_retries=budget)
        assert counts["reused"] == 0
        assert len(calls) == budget + 1
        outcome = next(r for r in records(answers) if r["id"] == target["id"])
        assert outcome["response_status"] == "response_failure"
        assert outcome["max_retries"] == budget and outcome["attempts"] == budget + 1
        stage_score.score(selected, prompts, answers, scores, max_retries=budget)
        with pytest.raises(ValueError, match="different retry policy"):
            stage_score.score(selected, prompts, answers, scores, max_retries=budget + 1)
        assert stage_answers.generate(prompts, answers, 1, "null", max_retries=budget)["generated"] == 0
        assert len(calls) == budget + 1

    for invalid in (-1, False, 1.5):
        with pytest.raises(ValueError, match="nonnegative integer"):
            stage_answers.generate(prompts, answers, 1, "null", max_retries=invalid)


@pytest.mark.parametrize("recoverable_on", [1, 2, 3])
def test_registered_repair_choice_applies_to_each_attempt_and_changes_cache(tmp_path, monkeypatch, recoverable_on):
    selected, prompts, target = _single_question_study(tmp_path)
    answers, scores = tmp_path / "answers.gz", tmp_path / "scores.gz"
    provider = stage_answers.fictional_reply
    calls = []

    def simulate(request, seed, scenario):
        if request["id"] == target["id"]:
            calls.append(request["id"])
            return _RAW if len(calls) == recoverable_on else "unscorable"
        return provider(request, seed, scenario)

    monkeypatch.setattr(stage_answers, "fictional_reply", simulate)
    for enabled in (False, True):
        calls.clear()
        counts = stage_answers.generate(prompts, answers, 1, "null", repair_before_retry=enabled)
        assert counts["reused"] == 0 and len(calls) == (recoverable_on if enabled else 3)
        outcome = next(r for r in records(answers) if r["id"] == target["id"])
        assert outcome["repair_before_retry"] is enabled
        if enabled:
            assert outcome["repair"]["attempt"] == recoverable_on and outcome["response"] == _CORRECTED
        else:
            assert outcome["repair"] is None and outcome["response_status"] == "response_failure"
        stage_score.score(selected, prompts, answers, scores, repair_before_retry=enabled)
        with pytest.raises(ValueError, match="different repair policy"):
            stage_score.score(selected, prompts, answers, scores, repair_before_retry=not enabled)
        assert stage_answers.generate(prompts, answers, 1, "null", repair_before_retry=enabled)["generated"] == 0


def test_answer_names_differ_from_question_ids_and_scores_keep_the_internal_ids(tmp_path):
    from quali_coding.preregistration.response_repair import repair_response
    from quali_coding.preregistration.study_contract import Request, decode_response

    selected, renamed, target = _single_question_study(tmp_path)
    # The model sees and answers under the name "Joy"; the question id stays internal.
    assert all(r["question_ids"] == ["joy"] and r["schema"]["required"] == ["Joy"] for r in records(renamed))
    contract = Request(target["id"], tuple(target["question_ids"]), target["messages"], target["schema"])
    corrected = _CORRECTED
    assert decode_response(contract, corrected) == corrected
    with pytest.raises(ValueError):
        decode_response(contract, {"joy": _CORRECTED["Joy"]})
    assert repair_response(contract, _RAW)[0] == corrected

    answers, scores = tmp_path / "archived.gz", tmp_path / "scores.gz"
    with artifact(answers) as out:
        for request in records(renamed):
            record = {"id": request["id"], "data_origin": "synthetic",
                      "response": stage_answers.fictional_reply(request, 1, "null")}
            if request["id"] == target["id"]:
                # A legacy archive: scoring itself repairs the misspelled answer name.
                record.update(attempts=2, response=corrected, failed_attempts=[
                    {"attempt": 1, "raw_response": _RAW, "reason": "Earlier checker rejected this"}])
            write_record(out, record)
    stage_score.score(selected, renamed, answers, scores)
    with gzip.open(scores, "rt") as stream:
        rows = list(csv.DictReader(stream))
    assert {r["question_id"] for r in rows} == {"joy"}
    repaired, = [r for r in rows if r["repaired_attempt"]]
    assert repaired["verdict"] == "Yes" and repaired["reference"] == "No"
    assert json.loads(repaired["corrected_fields"]) == _CORRECTED["Joy"]
    assert "normalized_question_ids" in json.loads(repaired["repair_operations"])


@pytest.mark.parametrize("dataset", ["quali-trends", "persuasion"])
def test_named_answers_are_scored_under_the_internal_ids(tmp_path, dataset):
    from quali_coding.preregistration import persuasion, quali_trends

    module = {"quali-trends": quali_trends, "persuasion": persuasion}[dataset]
    module.generate_source(tmp_path / "source")
    targets, questions, _ = module.select_inputs(tmp_path / "source", 5)
    chosen = list({target.get("role"): target for target in targets}.values())   # one per speaker role
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps({"data_origin": "synthetic", "targets": chosen, "questions": questions}))
    prompts, answers, scores = (tmp_path / f"{s}.gz" for s in ("prompts", "answers", "scores"))
    stage_prompts.render(selected, prompts, 5)
    stage_answers.generate(prompts, answers, 5, "null")
    stage_score.score(selected, prompts, answers, scores)
    # The value the model gave under each answer name, by condition and internal id.
    given = {}
    for request, answer in zip(records(prompts), records(answers)):
        assert request["schema"]["required"] != request["question_ids"]
        for name, qid in zip(request["schema"]["required"], request["question_ids"]):
            given[request["target_id"], request["condition_id"], qid] = answer["response"][name]["value"]
    with gzip.open(scores, "rt") as stream:
        rows = [row for row in csv.DictReader(stream) if row["is_derived"] == "0"]
    assert {row["question_id"] for row in rows} <= {question["id"] for question in questions}
    assert {(row["target_id"], row["condition_id"], row["question_id"]) for row in rows} == set(given)
    assert all(row["verdict"] == given[row["target_id"], row["condition_id"], row["question_id"]] for row in rows)
