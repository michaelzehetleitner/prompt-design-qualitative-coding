"""Check that the files the original import needs are on disk, without reading what they say.

The check looks only at file names, sizes and checksums. It decodes no workbook, transcript,
comment, codebook or exclusion list. The one file it reads is a dataset's own SHA256SUMS list,
to compare each listed file's bytes with the recorded checksum; the summary names files, never
checksums or content.

A file counts as required when the original import (stage_import.py, operation "original")
opens it through the dataset's select_inputs. Besides the dataset folders, that is the study
codebook of each dataset, the Quali-Trends rating contract, and the private lists of examples
to exclude for Civic and Persuasion. Those lists are looked up as the import does: first in the
dataset folder, then in preregistration/private next to the data directory.

Prints one JSON summary. Exit status 1 means a required file is missing, a file that marks
rehearsal data is present, or a listed checksum differs or cannot be checked.

With --inputs DATASET it prints only that dataset's folder and the paths of the files the
original import opens, found by the same rules. The pipeline uses this on real data to hash
those files, so the import reruns when one of them changes.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import sys

from quali_coding import paths
from quali_coding.dataset_adapters import goemotions as goemotions_native
from quali_coding.dataset_adapters import persuasion_for_good as persuasion_native
from quali_coding.dataset_adapters import quali_trends as quali_trends_native
from quali_coding.extract import _INTERVIEW_RE, _LEGACY_INTERVIEW_RE, iter_interview_paths
from quali_coding.preregistration import civic, persuasion, quali_trends
from quali_coding.preregistration.stage_import import _MANIFEST

# Dataset folders in the study's dataset order; the same folders as text_lengths.ROOTS.
FOLDERS = {"quali_trends": "Quali_Trends", "civic": "Civic", "goemotions": "GoEmotions",
           "persuasion": "Persuasion_for_Good"}
QUALI_OVERRIDE = "QUALI_DATASET_DIR"  # read by paths.find_dataset_directory
CHECKSUMS = "SHA256SUMS"
# Study codebooks that select_inputs reads for original data, relative to the codebook folder.
CODEBOOKS = {
    "quali_trends": "study/quali-trends.json",  # quali_trends._questions
    "civic": civic.CODEBOOK.relative_to(paths.CODEBOOK_DIR).as_posix(),
    "goemotions": "study/goemotions.json",  # goemotions._definitions
    "persuasion": "study/persuasion-for-good.json",  # persuasion._questions
}
# Private exclusion lists, relative to the folder that holds the datasets folder.
PRIVATE = civic.EXAMPLE_SOURCE_FILE.parent.relative_to(paths.DATA_DIR)

_GNU_LINE = re.compile(r"([0-9a-fA-F]{64}) [ *](.+)")
_BSD_LINE = re.compile(r"SHA256 \((.+)\) = ([0-9a-fA-F]{64})")


def _roots(data_dir: Path) -> dict[str, tuple[Path, str]]:
    roots = {name: (data_dir / folder, "data directory") for name, folder in FOLDERS.items()}
    if os.environ.get(QUALI_OVERRIDE):
        roots["quali_trends"] = (paths.find_dataset_directory(), QUALI_OVERRIDE)
    return roots


def _needs(dataset: str, root: Path, data_root: Path, codebook_dir: Path) -> list[tuple[str, list[Path]]]:
    """What the import opens, each as a description and its candidate paths in the order the import tries them."""
    private = data_root / PRIVATE
    codebook = ("study codebook", [codebook_dir / CODEBOOKS[dataset]])
    if dataset == "goemotions":
        return [("emotion labels", [root / goemotions_native._LABELS]),
                *((f"rater rows, part {i}", [root / name])
                  for i, name in enumerate(goemotions_native._RATING_FILES, 1)),
                codebook]
    if dataset == "civic":
        return [("consensus workbook", [root / civic.WORKBOOK]),
                ("example reports to exclude", [root / civic.LOCAL_EXCLUSIONS,
                                                private / civic.EXAMPLE_SOURCE_FILE.name]),
                ("single-coder workbook", [root / civic.SINGLE_CODER_WORKBOOK]),
                codebook]
    if dataset == "persuasion":
        return [("annotated dialogues", [root / persuasion_native._FILE]),
                ("example dialogues to exclude", [root / persuasion._EXAMPLE_DIALOGUE_FILE,
                                                  private / persuasion._EXAMPLE_DIALOGUE_FILE]),
                codebook]
    return [*((f"{name.removeprefix('kodierung_').removesuffix('.xlsx')} workbook", [root / "gold" / name])
              for name in quali_trends_native._WORKBOOKS),
            ("rating contract", [codebook_dir / paths.CONTRACT_PATH.relative_to(paths.CODEBOOK_DIR)]),
            codebook]


def _rehearsal_markers(dataset: str, root: Path) -> list[Path]:
    """Files whose presence makes the original import refuse the folder or treat it as rehearsal data."""
    markers = [root / _MANIFEST]
    if dataset == "quali_trends":
        markers.append(root / quali_trends._FIXTURE)
    return markers


def _size(path: Path) -> int | None:
    return path.stat().st_size if path.is_file() else None


def _tree(root: Path) -> tuple[list[str], int]:
    files = sorted(path for path in root.rglob("*") if path.is_file()) if root.is_dir() else []
    return [path.relative_to(root).as_posix() for path in files], sum(path.stat().st_size for path in files)


def _interview_paths(root: Path) -> dict[str, list[Path]]:
    """Interview transcripts found by the same file-name rule as the import; files are not opened."""
    folders = {"main": root / "interviews", "training": root / "interviews" / "Trainingsinterviews"}
    return {subset: list(iter_interview_paths(folder, include_legacy=True)) for subset, folder in folders.items()}


def _interviews(root: Path) -> dict:
    found = _interview_paths(root)
    matches = [_INTERVIEW_RE.match(p.name) or _LEGACY_INTERVIEW_RE.match(p.name) for ps in found.values() for p in ps]
    ids = Counter(match.group("id") for match in matches)
    return {
        "main": len(found["main"]), "training": len(found["training"]),
        "total": sum(map(len, found.values())),
        "legacy_names": sum(match.re is _LEGACY_INTERVIEW_RE for match in matches),
        "duplicate_ids": sorted((i for i, n in ids.items() if n > 1), key=int),
        # The import takes every transcript it finds; the code states no number for the original data.
        "expected_by_code": None,
    }


def _verify_checksums(root: Path, files: list[str], required: list[str]) -> dict | None:
    listing = root / CHECKSUMS
    if not listing.is_file():
        return None
    entries, unparsed = [], 0
    for line in listing.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if match := _GNU_LINE.fullmatch(line):
            digest, name = match.groups()
        elif match := _BSD_LINE.fullmatch(line):
            name, digest = match.groups()
        else:
            unparsed += 1
            continue
        entries.append((name, digest.lower()))
    missing, mismatched = [], []
    for name, digest in entries:
        path = root / name
        if not path.is_file():
            missing.append(name)
            continue
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                mismatched.append(name)
    listed = {posixpath.normpath(name) for name, _ in entries}
    return {
        "file": str(listing), "listed": len(entries),
        "matched": len(entries) - len(missing) - len(mismatched),
        "missing": missing, "mismatched": mismatched, "unparsed_lines": unparsed,
        "files_not_listed": sum(name not in listed and name != CHECKSUMS for name in files),
        "required_not_listed": [name for name in required if name not in listed],
    }


def check_dataset(dataset: str, root: Path, root_source: str, data_root: Path, codebook_dir: Path) -> dict:
    files, size = _tree(root)
    required, missing = [], []
    for what, candidates in _needs(dataset, root, data_root, codebook_dir):
        used = next((path for path in candidates if path.is_file()), None)
        entry = {"what": what, "path": str(used or candidates[0]), "present": used is not None,
                 "bytes": _size(used) if used else None}
        if len(candidates) > 1:
            entry["looked_in"] = [str(path) for path in candidates]
        required.append(entry)
        if used is None:
            missing.append(" or ".join(map(str, candidates)))
    markers = [str(path) for path in _rehearsal_markers(dataset, root) if path.exists()]
    under_root = [Path(e["path"]).relative_to(root).as_posix() for e in required
                  if Path(e["path"]).is_relative_to(root)]
    checksums = _verify_checksums(root, files, under_root)
    result = {"root": str(root), "root_from": root_source, "root_exists": root.is_dir(),
              "files": len(files), "bytes": size, "required": required, "missing": missing,
              "rehearsal_markers_present": markers}
    problems = bool(missing or markers or not root.is_dir())
    if dataset == "civic":
        examples = root / civic.LOCAL_EXAMPLES
        result["optional"] = [{"what": "prompt examples that replace the codebook's", "path": str(examples),
                               "present": examples.is_file()}]
    if dataset == "quali_trends":
        result["interviews"] = interviews = _interviews(root)
        problems |= interviews["total"] == 0 or bool(interviews["duplicate_ids"])
    result["checksums"] = checksums
    if checksums is not None:
        problems |= bool(checksums["missing"] or checksums["mismatched"] or checksums["unparsed_lines"])
    result["ok"] = not problems
    return result


def import_inputs(dataset: str, data_dir: Path, codebook_dir: Path) -> dict:
    """The dataset folder and every file the original import opens, by path; no file is opened.

    The pipeline passes the folder to the import as --root and hashes the files, so the import reruns when
    one of them changes. A missing file or a rehearsal marker stops here, as it would stop the import.
    """
    data_dir, codebook_dir = data_dir.expanduser().resolve(), codebook_dir.expanduser().resolve()
    root, _ = _roots(data_dir)[dataset]
    files, missing = [], []
    for _, candidates in _needs(dataset, root, data_dir.parent, codebook_dir):
        used = next((path for path in candidates if path.is_file()), None)
        if used is None:
            missing.append(" or ".join(map(str, candidates)))
        else:
            files.append(used)
    if dataset == "civic" and (root / civic.LOCAL_EXAMPLES).is_file():
        files.append(root / civic.LOCAL_EXAMPLES)  # opened when present: it replaces the codebook's examples
    if dataset == "quali_trends":
        files += [path for paths_found in _interview_paths(root).values() for path in paths_found]
    markers = [str(path) for path in _rehearsal_markers(dataset, root) if path.exists()]
    if not root.is_dir() or missing or markers:
        raise ValueError(f"{dataset}: " + "; ".join(
            ([f"no folder {root}"] if not root.is_dir() else [])
            + [f"missing {name}" for name in missing] + [f"rehearsal marker {name}" for name in markers]))
    return {"root": str(root), "files": [str(path) for path in files]}


def check(data_dir: Path, codebook_dir: Path) -> dict:
    data_dir, codebook_dir = data_dir.expanduser().resolve(), codebook_dir.expanduser().resolve()
    datasets = {name: check_dataset(name, root, source, data_dir.parent, codebook_dir)
                for name, (root, source) in _roots(data_dir).items()}
    return {"data_dir": str(data_dir), "private_dir": str(data_dir.parent / PRIVATE),
            "codebook_dir": str(codebook_dir), "ok": all(d["ok"] for d in datasets.values()),
            "datasets": datasets}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data-dir", type=Path, default=paths.DATA_DIR / "datasets",
                        help="Folder holding the four dataset folders (default: data/datasets)")
    parser.add_argument("--codebook-dir", type=Path, default=paths.CODEBOOK_DIR,
                        help="Folder holding study/ and rating_contract.json (default: codebook)")
    parser.add_argument("--inputs", choices=list(FOLDERS), metavar="DATASET",
                        help="Print only this dataset's folder and the files its original import opens, "
                             "for the pipeline; no checksums")
    args = parser.parse_args(argv)
    if args.inputs:
        try:
            listing = import_inputs(args.inputs, args.data_dir, args.codebook_dir)
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
        print(json.dumps(listing, ensure_ascii=False))
        return 0
    summary = check(args.data_dir, args.codebook_dir)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
