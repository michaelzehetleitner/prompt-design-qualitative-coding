from collections import Counter
import json
from pathlib import Path

import pytest

from quali_coding.dataset_adapters import persuasion_for_good as native
from quali_coding.preregistration import persuasion
from quali_coding.preregistration.synthetic_xlsx import write_xlsx


def test_native_fixture_exclusions_references_and_past_only_context(tmp_path):
    persuasion.generate_source(tmp_path)
    targets, questions, audit = persuasion.select_inputs(tmp_path, 42)
    assert set(audit["excluded_example_dialogues"]) == set(persuasion._FICTIONAL_EXCLUSIONS)
    assert audit["excluded_example_sentences"] == 7
    assert audit["selected_dialogues"] == 5
    assert audit["selected_by_role"] == {"persuader": 66, "persuadee": 56}
    assert len({t["target_id"] for t in targets}) == 122
    assert not any(t["cluster_id"] in persuasion._FICTIONAL_EXCLUSIONS for t in targets)
    assert Counter(q["role"] for q in questions) == {"persuader": 26, "persuadee": 22}
    assert all(q["id"].split(":") == [q["role"], q["label"]] for q in questions)
    assert all(q["label"] != "other" and q["example_source"] == "fictional rehearsal example"
               for q in questions)
    assert set(qid.split(":")[1] for qid in audit["added_definitions"]) == {
        "acknowledgement", "greeting", "closing", "you-are-welcome",
    }
    assert "persuader:you-are-welcome" not in audit["added_definitions"]
    for question in questions:
        positives = {t["cluster_id"] for t in targets if t["references"].get(question["id"]) == "Yes"}
        assert len(positives) >= 2
    foot = next(q for q in questions if q["id"] == "persuader:foot-in-the-door")
    assert foot["omitted_illustrations"] and "even little bits" not in str(foot["rules"])
    for target in targets:
        assert target["references"].keys() == {q["id"] for q in questions if q["role"] == target["role"]}
    lookup = {t["text"]: t for t in targets}
    assert lookup["Welcome to our library fundraiser."]["context"] == {
        "history_start": "(start of conversation)", "previous_messages": [],
        "earlier_sentences_in_target_message": [],
    }
    context = lookup["How will the books reach readers?"]["context"]
    assert context["earlier_sentences_in_target_message"] == ["I might if I knew a bit more."]
    assert context["previous_messages"] == [{
        "role": "persuader", "text": "Welcome to our library fundraiser. Would you like to contribute today?",
    }]
    target = lookup["In that case count me in for a pound."]
    assert target["context"]["history_start"] == "(earlier messages not shown)"
    assert target["context"]["previous_messages"] == [
        {"role": "persuadee", "text": "I might if I knew a bit more. How will the books reach readers?"},
        {"role": "persuader", "text": "The book bus visits the village on Fridays."},
    ]
    assert {k for k, v in target["references"].items() if v == "Yes"} == {
        "persuadee:agree-donation", "persuadee:provide-donation-amount",
    }
    other = lookup["The kettle is boiling."]
    # A sentence labelled only "other" is a human abstention for every code of its role.
    assert set(other["references"].values()) == {"not enough information"}
    assert not any("reference_other" in t for t in targets)


def test_other_with_an_asked_code_keeps_yes_and_no():
    asked = {"logical-appeal": "persuader:logical-appeal", "greeting": "persuader:greeting"}
    assert persuasion._references(["other", "greeting"], asked) == {
        "persuader:logical-appeal": "No", "persuader:greeting": "Yes"}
    assert persuasion._references(["greeting"], asked) == {
        "persuader:logical-appeal": "No", "persuader:greeting": "Yes"}
    assert persuasion._references(["other"], asked) == {
        "persuader:logical-appeal": "not enough information", "persuader:greeting": "not enough information"}


# This check uses the examples in the original coding guide.
def test_import_draws_the_supplied_number_of_sentences_per_label_and_role(tmp_path):
    from quali_coding.preregistration.stage_import import stage

    archive = tmp_path / "native.zip"
    output = tmp_path / "selected.json"
    stage("persuasion", "fixture", archive)
    drawn = []
    for cap in (None, 1):
        stage("persuasion", "import", output, archive, stratum_cap=cap)
        result = json.loads(output.read_text())
        audit = result["audit"]
        assert audit["per_primary_label_cap"] == (80 if cap is None else cap)
        counts = [n for by_label in audit["selected_by_role_and_primary"].values() for n in by_label.values()]
        assert sum(counts) == len(result["targets"])
        drawn.append(counts)
    # Every stratum of the invented source holds between one and five sentences.
    assert max(drawn[0]) == 5 and sum(drawn[0]) == 122
    assert set(drawn[1]) == {1} and len(drawn[1]) == len(drawn[0])
    with pytest.raises(ValueError, match="positive integer"):
        stage("persuasion", "import", output, archive, stratum_cap=0)
    with pytest.raises(ValueError, match="only to Persuasion"):
        stage("goemotions", "import", output, archive, stratum_cap=80)


@pytest.mark.original_corpus
def test_native_sampling_balances_dialogues_by_primary_and_keeps_source_definitions(tmp_path):
    header = ["", "B2", "B4", "Turn", "Unit", "er_label_1", "ee_label_1", "er_label_2", "ee_label_2"]
    rows = [header]
    for dialogue, count in [("one", 95), ("two", 2), ("three", 90)]:
        for turn in range(count):
            rows.append(["", dialogue, "0", str(turn), f"Invented greeting {dialogue}-{turn}",
                         "greeting", "", "acknowledgement", ""])
    write_xlsx(tmp_path / native._FILE, {"Sheet1": rows})
    targets, questions, audit = persuasion.select_inputs(tmp_path, 11)
    assert audit["selected_by_role_and_primary"]["persuader"]["greeting"] == 80
    assert audit["selected_by_role_and_primary"]["persuader"]["acknowledgement"] == 0
    assert Counter(t["cluster_id"] for t in targets) == {"one": 39, "two": 2, "three": 39}
    assert all(t["references"]["persuader:acknowledgement"] == "Yes" for t in targets)
    assert [t["target_id"] for t in targets] != [
        t["target_id"] for t in persuasion.select_inputs(tmp_path, 12)[0]]
    assert (targets, questions, audit) == persuasion.select_inputs(tmp_path, 11)
    for question in questions:
        assert Path(question["example_source"]["file"]).suffix == ".docx"
    documented = next(q for q in questions if q["id"] == "persuader:you-are-welcome")
    assert isinstance(documented["definition_source"], dict)


def test_private_exclusions_support_legacy_fixture_without_exposing_source_ids(tmp_path, monkeypatch):
    from hashlib import sha256

    ids = [f"made-up-legacy-{i}" for i in range(7)]
    marks = [sha256(label.encode("utf-8")).hexdigest() for label in ids]
    private = tmp_path / persuasion._EXAMPLE_DIALOGUE_FILE
    private.write_text("\n".join(marks) + "\n")
    assert persuasion._example_dialogue_hashes(tmp_path) == tuple(marks)

    # Replace one invented exclusion with an older archive's identifier format.
    # The old identifier must never enter the rehearsal selection or audit.
    workbook = tmp_path / "source"
    persuasion.generate_source(workbook)
    monkeypatch.setattr(persuasion, "_example_dialogue_hashes", lambda root: tuple(marks))
    iter_groups = native.iter_groups

    def legacy(root):
        for group in iter_groups(root):
            if group["id"] == persuasion._FICTIONAL_EXCLUSIONS[0]:
                group["id"] = ids[0]
            yield group

    monkeypatch.setattr(native, "iter_groups", legacy)
    targets, _, audit = persuasion.select_inputs(workbook, 42)
    assert set(audit["excluded_example_dialogues"]) == set(persuasion._FICTIONAL_EXCLUSIONS)
    assert all(t["cluster_id"] not in ids for t in targets)
