import random
import re
from itertools import product

import pytest

from quali_coding.preregistration.synthetic_interview_evidence import (
    _FREQUENCY, _LEVELS, _LEVEL_EPISODES, _OBSERVATIONS, _SELF_ASSESSMENT, evidence_passages,
)


TOPICS = ("kompetenz", "begeisterung", "frustration", "langeweile", "pruefungserwartung",
          "freude_interesse", "wichtigkeit", "nuetzlichkeit", "opportunitaetskosten",
          "benoetigte_anstrengung", "tatsaechliche_anstrengung")


def _wording(text):
    # A short alternative can occur inside another ("nie" in "fast nie").
    matches = [(len(phrase), i, phrase) for i, choices in enumerate(_FREQUENCY) for phrase in choices
               if re.search(rf"\b{re.escape(phrase)}\b", text)]
    return max(matches)[1:]


def _strength(text):
    return _wording(text)[0]


def test_each_setting_reports_an_independent_incident_and_together_they_support_the_recorded_labels():
    assert set(TOPICS) == set(_SELF_ASSESSMENT) == set(_OBSERVATIONS) == set(_LEVEL_EPISODES)
    for topic, level, trend, course in product(
        TOPICS, _LEVELS, ("Increase", "Decrease", "Constant", "Nicht-linear"), ("Ja", "Nein"),
    ):
        samples = evidence_passages(topic, level, trend, course, random.Random(71), courses=("Werklabor", "Leseatelier"))
        assert samples == evidence_passages(topic, level, trend, course, random.Random(71), courses=("Werklabor", "Leseatelier"))
        assert all(text and not re.search(r"\d|\{", text) for text in samples.values())
        assert samples["level"] == _SELF_ASSESSMENT[topic][_LEVELS.index(level)]
        if "-" in level:
            assert "zwischen" in samples["level"].lower()
        early, middle, late = [samples[k] for k in ("early", "middle", "late")]
        assert "ersten Wochen" in early and "Semestermitte" in middle and "letzten Wochen" in late
        assert all("Werklabor" not in s and "Leseatelier" not in s for s in (early, middle, late))
        a, b, c = map(_strength, (early, middle, late))
        assert {"Increase": a < b < c, "Decrease": a > b > c, "Constant": a == b == c,
                "Nicht-linear": a == c and a != b}[trend]
        course_a, course_b = samples["course_a"], samples["course_b"]
        assert "Werklabor" in course_a and "Leseatelier" not in course_a
        assert "Leseatelier" in course_b and "Werklabor" not in course_b
        assert (_strength(course_a) == _strength(course_b)) == (course == "Nein")
        if trend == "Constant" and course == "Nein":
            assert len({_wording(x)[1] for x in (early, middle, late, course_a, course_b)}) == 5
        if level in {"1", "5"}:
            strengths = [_strength(x) for x in (early, middle, late, course_a, course_b)]
            assert (max(strengths) <= 2 if level == "1" else min(strengths) >= 8)


def test_independent_missing_aspects_do_not_insert_replacement_claims():
    for level, trend, course in product(("2-3", "keine Angabe"), ("Constant", "Missing"), ("Nein", "not enough information")):
        sample = evidence_passages("kompetenz", level, trend, course, random.Random(5))
        assert all(bool(sample[k]) == (level == "2-3") for k in ("level", "level_detail"))
        assert all(bool(sample[k]) == (trend == "Constant") for k in ("early", "middle", "late"))
        assert all(bool(sample[k]) == (course == "Nein") for k in ("course_a", "course_b"))
    for invalid in (("0", None, None), (None, "flat", None), (None, None, "Yes")):
        with pytest.raises(ValueError):
            evidence_passages("kompetenz", *invalid, random.Random(1))


def test_seeds_vary_the_episode_and_the_direction_of_a_reversal():
    cases = [evidence_passages("nuetzlichkeit", "3", "Nicht-linear", "Ja", random.Random(seed)) for seed in range(12)]
    assert len({s["level_detail"] for s in cases}) == 2
    assert {_strength(s["early"]) < _strength(s["middle"]) for s in cases} == {True, False}
    assert {_strength(s["course_a"]) < _strength(s["course_b"]) for s in cases} == {True, False}
