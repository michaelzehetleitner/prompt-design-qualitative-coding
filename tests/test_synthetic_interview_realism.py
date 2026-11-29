"""Regression checks for the invented interviews; no original inputs are needed."""
import random
import re

from quali_coding.codebook import load_contract
from quali_coding.extract import docx_text
from quali_coding.preregistration.quali_trends import generate_source
from quali_coding.preregistration.synthetic_interview import interview_lengths, make_interview, word_count
from quali_coding.preregistration.synthetic_interview_evidence import evidence_passages


def test_written_interviews_follow_the_word_counts_in_the_plan(tmp_path):
    generate_source(tmp_path)
    files = sorted((tmp_path / "interviews").glob("*.docx"))
    training = sorted((tmp_path / "interviews" / "Trainingsinterviews").glob("*.docx"))
    assert (len(files), len(training)) == (24, 10)
    lengths = []
    for file in files + training:
        text, _ = docx_text(file)
        # Independent count. Count words spoken by either person, omitting speaker IDs.
        spoken = re.sub(r" #\d\d:\d\d:\d\d\.\d#", "", text)
        turns = [t.split(": ", 1) for t in spoken.split("\n\n")]
        assert all(speaker == ("I" if i % 2 == 0 else "B") for i, (speaker, _) in enumerate(turns))
        lengths.append(sum(len(re.findall(r"[^\W_]+(?:[-’'][^\W_]+)*", utterance))
                           for _, utterance in turns))
        assert not re.search(r"\d|\b(?:Increase|Decrease|Constant|Missing)\b|einstufen", spoken)
    assert tuple(lengths) == interview_lengths()


def test_clues_reach_the_transcript_in_separate_turns(monkeypatch):
    from quali_coding.preregistration import synthetic_interview as fixture

    seen = {}

    def record(topic, *args, **kwargs):
        clues = evidence_passages(topic, *args, **kwargs)
        seen[topic] = clues
        return clues

    monkeypatch.setattr(fixture, "evidence_passages", record)
    contract = load_contract()
    covered = set()
    lengths = interview_lengths()
    for number, length in enumerate(lengths):
        text, ratings = make_interview(number, length, contract)
        covered.update(ratings)
        turns = text.splitlines()
        for topic in ratings:
            clues = seen[topic]
            for phases in (("early", "middle", "late"), ("course_a", "course_b"), ("level_detail", "level")):
                snippets = [clues[p] for p in phases if clues[p]]
                if not snippets:
                    continue
                assert len(snippets) == len(phases)
                indices = [next(i for i, turn in enumerate(turns) if s in turn) for s in snippets]
                assert all(b - a >= 2 for a, b in zip(indices, indices[1:]))
            for clue in clues.values():
                if clue:
                    assert any(turn.startswith("B: ") and clue in turn for turn in turns)
        if length == min(lengths):
            assert 0 < len(ratings) < len(contract["items"])
    assert covered == {item["id"] for item in contract["items"]}


def test_missing_facets_stay_silent_and_course_evidence_needs_both_courses():
    contract = load_contract()
    courses = ("Bilder lesen", "Stadtgeschichten")
    for item in contract["items"]:
        topic = item["id"]
        missing = evidence_passages(topic, "keine Angabe", "Missing", "keine Angabe", random.Random(1))
        assert not any(missing.values())
        for verdict in ("Ja", "Nein"):
            clues = evidence_passages(topic, "3", "Nicht-linear", verdict, random.Random(2), courses=courses)
            for n, key in enumerate(("course_a", "course_b")):
                assert courses[n] in clues[key] and courses[1 - n] not in clues[key]
            assert len({clues[key] for key in ("early", "middle", "late")}) == 3
    assert word_count("I: Und dann?\n\nB: Zum E-Learning ging’s später.") == 6


def test_native_worker_consumes_the_roster_supplied_by_r(tmp_path):
    from pathlib import Path
    from zipfile import ZipFile

    from quali_coding.paths import ROOT
    from quali_coding.preregistration.stage_import import stage

    rows = (ROOT / "R/synthetic_interview_lengths.csv").read_text().splitlines()
    rows[1], rows[2] = rows[2], rows[1]
    plan = tmp_path / "swapped.csv"
    plan.write_text("\n".join(rows) + "\n")
    archive = tmp_path / "generated.zip"
    stage("quali_trends", "fixture", archive, interview_plan=plan)
    with ZipFile(archive) as bundle:
        first = Path(bundle.extract("interviews/ID_8001_extrahiert.docx", tmp_path))
    assert word_count(docx_text(first)[0]) == interview_lengths()[1]
