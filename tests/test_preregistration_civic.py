import json

import pytest

from quali_coding.dataset_adapters._xlsx import iter_xlsx_rows
from quali_coding.paths import CODEBOOK_DIR, DATASET_DIR
from quali_coding.preregistration import civic
from quali_coding.preregistration.conditions import CIVIC_MODEL_RULES, Condition, requests_for


def assert_selection_follows_rules(root, targets, questions, audit):
    rows = iter_xlsx_rows(root / civic.WORKBOOK, "Tabelle3")
    _, header = next(rows)
    columns = {name: column for column, name in header.items()}
    reports = [(n, row) for n, row in rows if row.get(columns["ID"])]
    source = root / civic.LOCAL_EXCLUSIONS
    exclusions = civic._exclusions(source if source.is_file() else civic.EXAMPLE_SOURCE_FILE)
    eligible = {
        f"report:{n}": row for n, row in reports
        if (row[columns["ID"]], civic._prompt_date(row[columns["promptDate"]])) not in exclusions
        and row.get(columns["dciv"], "").strip() not in {"", "."}
    }
    assert {t["target_id"] for t in targets} == eligible.keys()
    assert audit["source_reports"] == len(reports)
    assert audit["source_people"] == len({row[columns["ID"]] for _, row in reports})
    assert audit["selected_people"] == len({t["cluster_id"] for t in targets})
    assert audit["selected_targets"] == len(targets) == len(eligible)
    assert audit["excluded_example_reports"] == len(exclusions)
    assert audit["excluded_blank_reports"] == len(reports) - len(exclusions) - len(targets)

    candidates, source_names, _ = civic._questions(root)
    counts = {}
    for question in candidates:
        code = question["id"]
        column = columns[source_names[code]]
        counts[code] = sum(row.get(column) == "1" for row in eligible.values())
    assert audit["positive_counts"] == counts
    minimum = civic.MINIMUM_YES_REPORTS
    retained = {q["id"] for q in questions}
    assert audit["minimum_yes_reports"] == minimum
    assert retained == {code for code, n in counts.items() if n >= minimum}
    assert audit["excluded_low_support"] == {code: n for code, n in counts.items() if n < minimum}
    assert all(t["references"].keys() == retained for t in targets)
    for code in retained:
        ratings = [t["references"][code] for t in targets]
        assert ratings.count("Yes") == counts[code]
        assert ratings.count(None) == audit["invalid_reference_counts"].get(code, 0)


def test_consensus_selection_context_and_invalid_indicator(tmp_path):
    civic.generate_source(tmp_path)
    targets, questions, audit = civic.select_inputs(tmp_path, seed=17)
    assert_selection_follows_rules(tmp_path, targets, questions, audit)
    assert set(q["id"] for q in questions).isdisjoint(civic.OMITTED)
    assert all(q["example_source"] == civic.LOCAL_EXAMPLES for q in questions)
    assert all(q["example"] and q["definition"] for q in questions)
    assert audit["general_coding_rules"] == len(targets[0]["task_rules"])
    assert any("future is uncertain" in r for r in targets[0]["task_rules"])
    assert any("future" in r and "as if" in r for r in targets[0]["task_rules"])
    assert not any("I will vote later" in r or "I might meet up" in r for r in targets[0]["task_rules"])
    assert all(t["task_rules"] == targets[0]["task_rules"] for t in targets)
    assert all("example on the right" not in q["definition"].lower() for q in questions)
    for use_examples in (False, True):
        request, = requests_for(targets[0], questions, Condition(use_examples, False, False, "all"), 41)
        system = request.messages[0]["content"]
        manual_rules = targets[0]["task_rules"]
        model_rules = [shown for rule in manual_rules if (shown := CIVIC_MODEL_RULES.get(rule.strip(), rule))]
        assert "\n".join(["Task rules:", *(f"- {rule}" for rule in model_rules)]) in system
        assert system.index("Task rules:") < system.index("# Codes")
        # Version 2 leaves the codebook's ambiguity rule out; the other rules stay in order.
        assert manual_rules[3] == "If the text remains ambiguous, nothing is coded."
        # The codebook's rule on previous and following messages is left out: the context
        # instruction under the task text says it.
        assert manual_rules[2].startswith("Previous or following voice- or text-message")
        assert len(model_rules) == len(manual_rules) - 2 and "remains ambiguous" not in system
        assert "voice- or text-message" not in system
        assert "The context helps you understand the target text. Assess the codes for the target text only." in system
        assert "gives no clue" in model_rules[-1] and "choose No" in model_rules[-1]
        assert model_rules[:-1] == manual_rules[:2] + manual_rules[4:-1]
        assert system.count("Example (value: Yes):") == (len(questions) if use_examples else 0)
    assert "Exclusion of Rows" in questions[-1]["definition_source"]
    assert "sick and lying at home" not in questions[-1]["definition"]
    quarters = list(requests_for(targets[0], questions, Condition(False, False, False, "quarters"), 41))
    sizes = [len(r.question_ids) for r in quarters]
    assert len(quarters) == 4 and max(sizes) - min(sizes) <= 1
    assert sorted(qid for r in quarters for qid in r.question_ids) == sorted(q["id"] for q in questions)
    by_row = {r["target_id"]: r for r in targets}
    assert by_row["report:7"]["references"]["conversation"] is None
    assert by_row["report:5"]["references"]["school"] == "Yes"
    assert by_row["report:5"]["references"]["conversation"] == "No"
    assert {"report:3", "report:4", "report:13"}.isdisjoint(by_row)
    assert by_row["report:2"]["context"] == {"previous_report": None, "next_report": by_row["report:5"]["text"]}
    # The two middle reports share a date and appear beside each other in workbook order.
    for key, before, after in [("report:5", "report:2", "report:6"), ("report:6", "report:5", "report:7")]:
        assert by_row[key]["context"] == {
            "previous_report": by_row[before]["text"], "next_report": by_row[after]["text"]
        }
    assert by_row["report:7"]["context"] == {"previous_report": by_row["report:6"]["text"], "next_report": None}
    for target in targets:
        same_person = {t["text"] for t in targets if t["cluster_id"] == target["cluster_id"]}
        assert all(c in same_person for c in target["context"].values() if c is not None)
    assert civic.select_inputs(tmp_path, seed=19) == (targets, questions, audit)


def test_import_applies_the_supplied_threshold_to_the_same_invented_source(tmp_path, monkeypatch):
    from quali_coding.preregistration.stage_import import stage

    # These eligibility checks need only three invented column names.
    columns = {code: code for code in ("conversation", "internal", "teachers")}
    monkeypatch.setattr(civic, "_questions", lambda root: ([{"id": k} for k in columns], columns, []))
    # The invented workbook then lacks the full code layout that the single-coder reader needs.
    monkeypatch.setattr(civic, "_single_coder_references", lambda root, targets, questions: {})
    archive = tmp_path / "native.zip"
    output = tmp_path / "selected.json"
    stage("civic", "fixture", archive)
    selections = []
    for threshold in (None, 1):
        stage("civic", "import", output, archive, minimum_yes_reports=threshold)
        result = json.loads(output.read_text())
        assert result["audit"]["minimum_yes_reports"] == (15 if threshold is None else threshold)
        retained = {q["id"] for q in result["questions"]}
        assert all(set(t["references"]) == retained for t in result["targets"])
        selections.append(retained)
    assert "teachers" in selections[1] - selections[0]


def test_missing_example_source_stops_before_selection(tmp_path):
    civic.generate_source(tmp_path)
    p = tmp_path / civic.LOCAL_EXCLUSIONS
    p.write_text(p.read_text().replace("2030-01-02", "2040-01-02"))
    with pytest.raises(ValueError, match="exactly one workbook report"):
        civic.select_inputs(tmp_path, 2)


# This check uses the examples in the original coding guide.
@pytest.mark.original_corpus
def test_original_questions_choose_typical_and_original_not_felt_rule(tmp_path):
    questions, _, _ = civic._questions(tmp_path)
    options = json.loads(civic.CODEBOOK.read_text())["tasks"][0]["options"]
    by_code = {q["id"]: q for q in questions}
    for o in options:
        if o["code"] == "no_civic_moment":
            q = by_code[o["code"]]
            assert q["definition"].rstrip(".") in o["rules"][0]["text"]
            assert q["example"] == o["examples"][0]["input"]
        elif o["code"] not in civic.OMITTED:
            assert by_code[o["code"]]["example"] == next(e["input"] for e in o["examples"] if e["kind"] == "typical")


@pytest.mark.original_corpus
def test_selection_follows_rules_if_native_data_are_available():
    root = DATASET_DIR.parent / "Civic"
    if not (root / civic.WORKBOOK).is_file() or not civic.EXAMPLE_SOURCE_FILE.is_file():
        pytest.skip("The private source workbook and matching audit are available only in the project.")
    targets, questions, audit = civic.select_inputs(root, 17)
    assert_selection_follows_rules(root, targets, questions, audit)


def _sheet_parts(root):
    """Each single coder's coded parts by (person, date, text), read straight from the invented sheet."""
    _, header = next(iter_xlsx_rows(root / "gold/Reliability.xlsx", "Tabelle1"))
    by_name = {name: column for column, name in header.items()}
    # The invented sheet names its columns after the invented consensus columns, with the coder's prefix.
    consensus = json.loads((CODEBOOK_DIR / "rehearsal/civic-identity.json").read_text())["columns"]
    parts = {}
    for name, prefix in civic.SINGLE_CODERS.items():
        columns = {code: by_name[prefix + column] for code, column in consensus.items()}
        for number, row in iter_xlsx_rows(root / "gold/Reliability.xlsx", "Tabelle1"):
            person = row.get(by_name[f"{prefix}id"])
            if number == 1 or not person or row.get(by_name[f"{prefix}na"]) == "1":
                continue
            key = (person, row[by_name[f"{prefix}dat"]], row[by_name[f"{prefix}con"]])
            parts.setdefault(name, {}).setdefault(key, []).append(
                {code for code, column in columns.items() if row.get(column) == "1"})
    return parts


def test_single_coders_any_part_rule_on_invented_reports(tmp_path):
    civic.generate_source(tmp_path)
    targets, questions, audit = civic.select_inputs(tmp_path, seed=17)
    rows = iter_xlsx_rows(tmp_path / civic.WORKBOOK, "Tabelle3")
    _, header = next(rows)
    names = {name: column for column, name in header.items()}
    key_of = {f"report:{n}": (row[names["ID"]], row[names["promptDate"]], row[names["dciv"]]) for n, row in rows}
    parts = _sheet_parts(tmp_path)
    codes = [q["id"] for q in questions]
    for name in civic.SINGLE_CODERS:
        coded = {t["target_id"]: t for t in targets if name in t.get("references_single", {})}
        report_parts = {key: p for key, p in parts[name].items() if key in {key_of[t] for t in coded}}
        assert len(coded) == len(report_parts) == audit["single_coders"][name]["reports"]
        for target_id, target in coded.items():
            references = target["references_single"][name]
            # Yes if the coder gave the code to any part of the report, otherwise No.
            given = set().union(*parts[name][key_of[target_id]])
            assert list(references) == codes == list(target["references"])
            assert references == {code: "Yes" if code in given else "No" for code in codes}
        split = [k for k, p in report_parts.items() if len(p) > 1]
        assert len(split) == audit["single_coders"][name]["reports_in_parts"] == 12
        # Every split report carries different codes in its parts, and each part alone would miss a Yes.
        assert all(len({frozenset(p) for p in report_parts[k]}) > 1 for k in split)
    first, second = audit["single_coders"]["rater_1"], audit["single_coders"]["rater_2"]
    assert (first["source_column_prefix"], second["source_column_prefix"]) == ("i", "e")
    assert first["rows_left_out"] == {"no_answer": 1}
    assert second["rows_left_out"] == {"no_answer": 1, "no_report_link": 1}
    assert (first["reports"], second["reports"]) == (48, 47)
    assert second["codes_without_yes"] == ["belonging"] and first["codes_without_yes"] == []
    assert audit["single_coder_rule"] == civic.SINGLE_CODER_RULE
    # Rater 1 leaves out the first code of participant E's day-2 report: the single-coder reference differs from the consensus.
    assert any(t["references_single"]["rater_1"] != t["references"]
               for t in targets if "rater_1" in t.get("references_single", {}))


def test_single_coder_references_do_not_change_the_prompts(tmp_path):
    civic.generate_source(tmp_path)
    targets, questions, _ = civic.select_inputs(tmp_path, seed=17)
    target = next(t for t in targets if "references_single" in t)
    bare = {k: v for k, v in target.items() if k != "references_single"}
    for condition in (Condition(False, False, False, "all"), Condition(True, True, True, "quarters")):
        assert list(requests_for(target, questions, condition, 41)) == list(requests_for(bare, questions, condition, 41))


def test_scores_have_one_row_per_single_coder_with_the_same_model_answer(tmp_path):
    import csv
    import gzip

    from quali_coding.preregistration import stage_answers, stage_prompts, stage_score

    civic.generate_source(tmp_path / "source")
    targets, questions, _ = civic.select_inputs(tmp_path / "source", 5)
    chosen = [next(t for t in targets if set(t.get("references_single", {})) == {"rater_1", "rater_2"}),
              next(t for t in targets if "references_single" not in t)]
    selected = tmp_path / "selected.json"
    selected.write_text(json.dumps({"data_origin": "synthetic", "targets": chosen, "questions": questions}))
    prompts, answers, scores = (tmp_path / f"{s}.gz" for s in ("prompts", "answers", "scores"))
    stage_prompts.render(selected, prompts, 5)
    stage_answers.generate(prompts, answers, 5, "null")
    stage_score.score(selected, prompts, answers, scores)
    with gzip.open(scores, "rt") as stream:
        rows = list(csv.DictReader(stream))
    raters = {t["target_id"]: {r["rater"] for r in rows if r["target_id"] == t["target_id"]} for t in chosen}
    assert raters == {chosen[0]["target_id"]: {"reference", "rater_1", "rater_2"}, chosen[1]["target_id"]: {"reference"}}
    by_judgment = {}
    for row in rows:
        by_judgment.setdefault((row["target_id"], row["condition_id"], row["question_id"]), set()).add(row["verdict"])
        refs = chosen[0] if row["target_id"] == chosen[0]["target_id"] else chosen[1]
        expected = refs["references"] if row["rater"] == "reference" else refs["references_single"][row["rater"]]
        assert row["reference"] == expected[row["question_id"]]
    assert all(len(verdicts) == 1 for verdicts in by_judgment.values())
