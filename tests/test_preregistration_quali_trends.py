from collections import Counter
import re

import pytest

from helpers import make_contract, make_human_workbook, make_transcript
from quali_coding.human import load_human_reference
from quali_coding.paths import CODEBOOK_DIR
from quali_coding.preregistration import quali_trends
from quali_coding.preregistration.conditions import Condition, requests_for
from quali_coding.preregistration.quali_trends import ABSTENTION, PLACEHOLDER, _questions, generate_source, select_inputs


def test_only_known_training_roster_can_explain_rater_b_metadata(tmp_path):
    workbook = tmp_path / "rater_b.xlsx"
    make_human_workbook(workbook, metadata={"reviewer": "rater_b", "interviews": "881, 882"})
    arguments = {"transcript": make_transcript("105", "B: Interview", tmp_path=tmp_path),
                 "contract": make_contract(), "interview_id": "105", "allow_missing": True}
    with pytest.raises(ValueError, match="absent from workbook metadata"):
        load_human_reference(workbook, **arguments, training_roster=frozenset({"881", "777"}))
    reference = load_human_reference(workbook, **arguments, training_roster=frozenset({"881", "882"}))
    assert reference["reference_source"]["interview_absent_from_metadata"]


def test_reads_native_fixture_with_rater_a_for_all_and_rater_b_where_it_exists(tmp_path):
    generate_source(tmp_path)
    targets, questions, audit = select_inputs(tmp_path, 28)
    assert audit["interviews"] == len(targets) == 34
    assert audit["interviews_with_rater_b"] == audit["main_with_stale_roster"] == 24
    assert (audit["judgments_rater_a"], audit["judgments_rater_b"]) == (1122, 792)
    # Invented examples are substitutes and are not cut from the invented interviews.
    assert audit["example_passages_cut"] == audit["example_interviews_cut"] == 0
    assert all(len(question["examples"]) == 1 for question in questions)
    assert all(t["target_id"] == t["cluster_id"] for t in targets)
    without_b = {t["target_id"] for t in targets if t["references_b"] is None}
    assert without_b == {str(i) for i in range(8101, 8111)}
    assert any(t["references"] != t["references_b"] for t in targets if t["references_b"])
    assert Counter(len(q["options"]) for q in questions) == {9: 11, 4: 11, 2: 11}
    for t in targets:
        for field in ("references", "references_b"):
            if t[field] is None:
                continue
            assert t[field].keys() == {q["id"] for q in questions}
            assert all(t[field][q["id"]] in [*q["options"], ABSTENTION] for q in questions)
    assert {t["references"]["kompetenz/kontextabhaengigkeit"] for t in targets} == {"Ja", "Nein", ABSTENTION}
    with pytest.raises(FileExistsError):
        generate_source(tmp_path)


def test_cut_replaces_passages_and_merges_overlapping_spans():
    text = ("I: Wie war der Kurs?\nB: Am Anfang war das echt, ähm, schwer für mich. Dann wurde es besser, "
            "weil ich mehr geübt habe. Am Ende war es gut.\nI: Danke.")
    first = "Am Anfang war das echt schwer für mich. Dann wurde es besser"
    overlapping = "Dann wurde es besser, weil ich mehr geübt habe."
    separate = "Am Ende … gut."
    spans = [quali_trends.locate_passage(p, text) for p in (first, overlapping, separate)]
    assert None not in spans
    cut, passages, words = quali_trends.cut_spans(text, spans)
    assert passages == 2 and cut.count(PLACEHOLDER) == 2
    assert words == len(text.split()) - len(cut.split()) + 2 * len(PLACEHOLDER.split())
    assert "geübt" not in cut and "Anfang" not in cut and "Ende" not in cut
    assert cut.startswith("I: Wie war der Kurs?\nB: " + PLACEHOLDER) and cut.endswith(PLACEHOLDER + ".\nI: Danke.")
    # A passage that is not in the text, or occurs twice, is not placed.
    assert quali_trends.locate_passage("Das Seminar war langweilig und viel zu lang.", text) is None
    assert quali_trends.locate_passage("Dann wurde es besser", text + " Dann wurde es besser.") is None


def test_an_example_passage_that_cannot_be_placed_stops_the_selection(tmp_path, monkeypatch):
    generate_source(tmp_path)
    targets, _, _ = select_inputs(tmp_path, 28)
    (tmp_path / quali_trends._FIXTURE).unlink()
    questions, _ = _questions(True)
    source = next(t for t in targets if t["target_id"] == "8101")
    quoted = " ".join(source["text"].split()[40:70])
    passages = [{"question_id": "q/placed", "interview_id": "8101", "text": quoted},
                {"question_id": "q/absent", "interview_id": "1", "text": "Nicht in den Daten."}]
    monkeypatch.setattr(quali_trends, "_questions", lambda synthetic: (questions, passages))
    cut_targets, _, audit = select_inputs(tmp_path, 28)
    assert (audit["example_passages_cut"], audit["example_interviews_cut"]) == (1, 1)
    assert audit["example_passages_without_interview"] == 1
    assert PLACEHOLDER in next(t for t in cut_targets if t["target_id"] == "8101")["text"]
    passages.append({"question_id": "q/lost", "interview_id": "8001", "text": "Frei erfundener Satz ohne Vorlage."})
    with pytest.raises(ValueError, match=r"q/lost \(interview 8001\)"):
        select_inputs(tmp_path, 28)


def test_real_examples_are_selected_once_in_full_bundle_and_fixture_contains_no_participant_quotes():
    if not (CODEBOOK_DIR / "study" / "quali-trends.json").is_file():
        pytest.skip("The study codebook with original manual examples is available only in the project.")
    live, passages = _questions(False)
    fixture, _ = _questions(True)
    assert len(passages) == sum(len(question["examples"]) for question in live)
    assert [p["question_id"] for p in passages] == [q["id"] for q in live]
    assert all(len(question["examples"]) == 1 for question in [*live, *fixture])
    for real, invented in zip(live, fixture):
        for field in ("label", "question", "definition", "options", "option_descriptions", "rules"):
            assert real[field] == invented[field]
        assert real["examples"][0]["text"] != invented["examples"][0]["text"]
        assert real["examples"][0]["verdict"] == invented["examples"][0]["verdict"]
    target = {"dataset": "quali-trends", "cluster_id": "1", "target_id": "1", "text": "Fiktives Interview."}
    for switch in (True, False):
        rendered, = requests_for(target, live, Condition(switch, False, False, "all"), 45)
        system, user = (message["content"] for message in rendered.messages)
        shared = {q["examples"][0]["text"] for q in live if q["id"].endswith("/kontextabhaengigkeit")}
        assert len(shared) == 1
        # The shared example stands inside each of its 11 codes.
        assert system.count(f"Example (value: Ja):\n{shared.pop()}") == (11 if switch else 0)
        assert not re.search(r"\(\s*ID\s*\d+", system + user)
    for bundle in ("quarters", "halves"):
        for request in requests_for(target, live, Condition(False, False, False, bundle), 45):
            counts = Counter(qid.split("/")[0] for qid in request.question_ids)
            assert set(counts.values()) == {3}
