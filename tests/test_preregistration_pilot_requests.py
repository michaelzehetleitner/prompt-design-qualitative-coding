from collections import Counter
import json

import pytest

from study_common.coder_common import sha256_text
from quali_coding.providers.batch_format import BatchLines
from study_common.coder_stage_io import artifact, write_record
from quali_coding.preregistration.stage_pilot_requests import DATASETS, build as _build
from quali_coding.preregistration.study_contract import conditions


MODEL, EFFORT, CAP = "gpt-6-luna", "none", 16384
LINES = BatchLines(MODEL, EFFORT, CAP)


def build(*args, **kwargs):
    return _build(*args, answer_token_cap=CAP, **kwargs)


def _write(path, rows):
    with artifact(path) as out:
        for row in rows:
            write_record(out, row)


@pytest.fixture
def source(tmp_path):
    rows_by_dataset = {}
    archives = []
    for dataset in DATASETS:
        rows = []
        for condition in conditions():
            for i in range(3):
                rows.append({
                    "id": sha256_text(f"{dataset}-{condition.id}-{i}"), "data_origin": "synthetic",
                    "condition_id": condition.id, "target_id": f"fiction-{i}", "question_ids": ["alpha"],
                    "messages": [{"role": "user", "content": "Fictional text " + "🍐" * i}],
                    "schema": {"type": "object", "properties": {"alpha": {"type": "string"}}},
                })
        path = tmp_path / f"{dataset}.jsonl.gz"
        _write(path, rows)
        rows_by_dataset[dataset] = rows
        archives.append(path)
    return archives, rows_by_dataset


def test_pilot_accepts_only_settings_of_the_supplied_grouping_levels(tmp_path, source):
    archives, _ = source
    out = tmp_path / "pilot.jsonl"
    build(out, MODEL, EFFORT, 250, 1_000_000, archives, ["single", "quarters", "halves", "all"])
    with pytest.raises(ValueError, match="Unregistered pilot condition"):
        build(out, MODEL, EFFORT, 250, 1_000_000, archives, ["single", "all"])


def test_selected_requests_unchanged_balanced_across_settings_and_longest_reserved(tmp_path, source):
    archives, rows_by_dataset = source
    by_id = {r["id"]: (d, r) for d, rows in rows_by_dataset.items() for r in rows}
    out = tmp_path / "pilot.jsonl"
    build(out, MODEL, EFFORT, 250, 1_000_000, archives)
    content = out.read_bytes()
    lines = content.splitlines(keepends=True)
    ids = [json.loads(line)["id"] for line in lines]
    assert len(ids) == len(set(ids)) == 250
    # The pilot file holds the study requests themselves; the shared code builds the provider lines.
    for key, line in zip(ids, lines, strict=True):
        assert json.loads(line) == by_id[key][1]
    dataset_counts = Counter(by_id[key][0] for key in ids)
    cell_counts = Counter((by_id[key][0], by_id[key][1]["condition_id"]) for key in ids)
    assert sorted(dataset_counts.values()) == [62, 62, 63, 63]
    assert len(cell_counts) == 4 * 32 and set(cell_counts.values()) == {1, 2}
    for condition in conditions():
        if condition.quote and condition.reasoning:
            rows = [r for r in rows_by_dataset["quali-trends"] if r["condition_id"] == condition.id]
            longest = max(rows, key=lambda r: len(LINES.line(r)))
            assert longest["id"] in ids

    # Archive order cannot change the membership or byte order. The exact byte
    # count is accepted and a one-byte overrun preserves the prior finished file.
    for path, rows in zip(archives, rows_by_dataset.values(), strict=True):
        _write(path, reversed(rows))
    upload = sum(len(LINES.line(by_id[key][1])) for key in ids)
    build(out, MODEL, EFFORT, 250, upload, archives)
    assert out.read_bytes() == content
    with pytest.raises(ValueError, match="byte cap"):
        build(out, MODEL, EFFORT, 250, upload - 1, archives)
    assert out.read_bytes() == content


@pytest.mark.parametrize("origin", ["real", None])
def test_rejects_any_source_row_with_non_synthetic_or_absent_origin(tmp_path, source, origin):
    archives, rows = source
    last = rows["civic"][-1]
    if origin:
        last["data_origin"] = origin
    else:
        del last["data_origin"]
    _write(archives[1], rows["civic"])
    out = tmp_path / "pilot.jsonl"
    with pytest.raises(ValueError, match="synthetic"):
        build(out, MODEL, EFFORT, 8, 1_000_000, archives)
    assert not out.exists()


def test_rejects_duplicate_ids_and_impossible_counts(tmp_path, source):
    archives, rows = source
    out = tmp_path / "pilot.jsonl"
    for count in (7, sum(map(len, rows.values())) + 1):
        with pytest.raises(ValueError, match="count"):
            build(out, MODEL, EFFORT, count, 1_000_000, archives)
    rows["persuasion"][0]["id"] = rows["civic"][0]["id"]
    _write(archives[2], rows["persuasion"])
    with pytest.raises(ValueError, match="unique"):
        build(out, MODEL, EFFORT, 250, 1_000_000, archives)
    assert not out.exists()
