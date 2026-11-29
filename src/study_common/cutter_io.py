"""The one JSON reader/writer set for every caller."""

from __future__ import annotations

import json
from pathlib import Path


class ContractError(ValueError):
    """A record violates one of the shared contracts."""


def require_condition(condition, message):
    if not condition:
        raise ContractError(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    """Pretty JSON, UTF-8, trailing newline, NaN rejected, parents created."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path, rows):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    return target


def canonical_json(value):
    """Sorted keys, no whitespace: the key for caches and ledgers."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
