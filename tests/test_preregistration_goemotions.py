import csv
import json

import pytest

from quali_coding.preregistration.goemotions import (
    REHEARSAL_NEUTRAL_TARGET,
    generate_source,
    select_inputs,
)


def test_native_fixture_flows_through_sampling_and_exclusions(tmp_path):
    generate_source(tmp_path)
    targets, questions, audit = select_inputs(tmp_path, 17, neutral_target=REHEARSAL_NEUTRAL_TARGET)

    assert len(questions) == len(audit["example_ids"]) == 27
    assert all(q["example"] and q["definition"] for q in questions)
    assert next(q for q in questions if q["id"] == "admiration")["definition"] == (
        "Finding something impressive or worthy of respect."
    )
    assert audit["eligible_after_examples"]["neutral"] == 12
    assert audit["selected_by_stratum"]["neutral"] == 8
    assert audit["selected_by_stratum"]["grief"] == 2
    assert audit["example_ids"]["grief"] == "example-grief"  # Two unanimous raters suffice as an example.
    assert audit["example_ids"]["joy"] in {"example-joy", "example-tie-joy"}
    assert audit["examples_removed_from_eligible"] == 26  # The two-vote example was already ineligible.
    assert audit["excluded_before_example_removal"] == {
        "very_unclear": 2, "multiple_qualifying_emotions": 1, "insufficient_votes": 2,
    }

    target_ids = {row["target_id"] for row in targets}
    assert len(target_ids) == len(targets) == audit["selected_targets"]
    assert target_ids.isdisjoint(audit["example_ids"].values())
    assert target_ids.isdisjoint({"unclear", "unclear-unanimous", "several-emotions", "too-few-votes"})
    assert "lower-count-joy" in target_ids
    assert len({row["cluster_id"] for row in targets}) == audit["selected_threads"] == 9
    assert audit["source_comments"] == 99
    labels = {q["id"] for q in questions}
    for row in targets:
        assert set(row["references"]) == labels
        yes = [key for key, value in row["references"].items() if value == "Yes"]
        if row["target_id"].startswith("neutral-"):
            # A neutral comment is a human abstention for every emotion.
            assert set(row["references"].values()) == {"not enough information"}
        else:
            assert len(yes) == 1 and row["target_id"].endswith(yes[0])


def test_seeded_ties_and_sampling_enforce_actual_limits(tmp_path):
    generate_source(tmp_path)
    with pytest.raises(ValueError, match="Neutral pool has 12 eligible comments, below the required 500"):
        select_inputs(tmp_path, 17)
    with pytest.raises(FileExistsError):
        generate_source(tmp_path)

    def selected(seed):
        return select_inputs(tmp_path, seed, neutral_target=4, emotion_target=1)

    assert selected(17) == selected(17)
    targets, _, audit = selected(17)
    assert audit["selected_by_stratum"] == {
        **{label: 1 for label in audit["example_ids"]}, "neutral": 4,
    }
    assert len(targets) == 31
    assert {selected(i)[2]["example_ids"]["joy"] for i in range(12)} == {"example-joy", "example-tie-joy"}
    assert {r["target_id"] for r in targets} != {r["target_id"] for r in selected(18)[0]}


def test_import_applies_the_supplied_vote_threshold_to_the_same_invented_source(tmp_path):
    from quali_coding.preregistration.stage_import import stage

    archive = tmp_path / "native.zip"
    output = tmp_path / "selected.json"
    stage("goemotions", "fixture", archive)
    selections = []
    for votes in (None, 2):
        stage("goemotions", "import", output, archive, reference_votes=votes)
        result = json.loads(output.read_text())
        assert result["audit"]["reference_votes"] == (3 if votes is None else votes)
        selections.append({t["target_id"] for t in result["targets"]})
    # Two raters chose curiosity for this comment and one chose joy.
    assert selections[1] - selections[0] == {"too-few-votes"}
    with pytest.raises(ValueError, match="positive integer"):
        stage("goemotions", "import", output, archive, reference_votes=0)
    with pytest.raises(ValueError, match="only to GoEmotions"):
        stage("civic", "import", output, archive, reference_votes=3)


def test_import_draws_the_supplied_number_of_comments_per_emotion(tmp_path):
    from quali_coding.preregistration.stage_import import stage

    archive = tmp_path / "native.zip"
    output = tmp_path / "selected.json"
    stage("goemotions", "fixture", archive)
    drawn = []
    for cap in (None, 1):
        stage("goemotions", "import", output, archive, emotion_target=cap)
        audit = json.loads(output.read_text())["audit"]
        assert audit["emotion_target"] == audit["production_targets"]["per_emotion"] == (80 if cap is None else cap)
        counts = dict(audit["selected_by_stratum"])
        assert counts.pop("neutral") == 8
        drawn.append(counts)
    # The invented source holds two eligible comments for most emotions and four for joy.
    assert set(drawn[0].values()) == {2, 4} and set(drawn[1].values()) == {1}
    with pytest.raises(ValueError, match="Sample sizes must be positive"):
        stage("goemotions", "import", output, archive, emotion_target=0)
    with pytest.raises(ValueError, match="only to GoEmotions"):
        stage("persuasion", "import", output, archive, emotion_target=80)


def test_duplicate_native_rater_cannot_create_votes(tmp_path):
    generate_source(tmp_path)
    path = tmp_path / "goemotions/data/full_dataset/goemotions_1.csv"
    with path.open(newline="", encoding="utf-8") as stream:
        rows = csv.reader(stream)
        next(rows)
        first = next(rows)
    with path.open("a", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerow(first)
    with pytest.raises(ValueError, match="Duplicate GoEmotions comment and rater"):
        select_inputs(tmp_path, 17, neutral_target=4)


def test_neutral_comment_is_a_human_abstention_for_every_emotion():
    from quali_coding.preregistration.goemotions import _references
    assert _references("joy", ["joy", "anger"]) == {"joy": "Yes", "anger": "No"}
    assert _references("neutral", ["joy", "anger"]) == {
        "joy": "not enough information", "anger": "not enough information"}
