"""File contracts at the boundaries of the cached offline experiment."""
from __future__ import annotations

from contextlib import contextmanager
import gzip
import io
import json
import os
from pathlib import Path
import tempfile


@contextmanager
def artifact(path: Path):
    """Publish only complete artifacts. Identical input yields identical gzip bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as binary:
            tmp = Path(binary.name)
            if path.suffix == ".gz":
                with gzip.GzipFile(filename="", mode="wb", fileobj=binary, mtime=0, compresslevel=3) as gz:
                    with io.TextIOWrapper(gz, encoding="utf-8", newline="") as out:
                        yield out
            else:
                with io.TextIOWrapper(binary, encoding="utf-8", newline="") as out:
                    yield out
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def write_record(out, record: dict) -> None:
    out.write(json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def records(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)
