"""Create a rehearsal archive, import its verified fixtures, or read a local original corpus."""
import argparse
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

from study_common.coder_stage_io import artifact, write_record

from .collection_policy import RELEASE_GATE_FIELD, release_gate


_MANIFEST = "fixture-manifest.json"


def _write_fixture_archive(module, dataset: str, output: Path, interview_plan: Path | None = None) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as workspace:
        root = Path(workspace) / "source"
        options = {"interview_plan": interview_plan} if interview_plan is not None else {}
        module.generate_source(root, **options)
        temporary = Path(workspace) / "native.zip"
        files = {}
        with zipfile.ZipFile(temporary, "x") as archive:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    name = path.relative_to(root).as_posix()
                    contents = path.read_bytes()
                    files[name] = sha256(contents).hexdigest()
                    archive.writestr(zipfile.ZipInfo(name), contents, compress_type=zipfile.ZIP_DEFLATED)
            manifest = {"origin": "synthetic", "dataset": dataset, "files": files}
            archive.writestr(zipfile.ZipInfo(_MANIFEST), json.dumps(manifest))
        temporary.replace(output)


def _unpack_fixture(path: Path, dataset: str, root: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        if members.count(_MANIFEST) != 1:
            raise ValueError("Rehearsal import requires exactly one synthetic fixture manifest")
        manifest = json.loads(archive.read(_MANIFEST))
        files = manifest.get("files") if isinstance(manifest, dict) else None
        source_dataset = manifest.get("dataset") if isinstance(manifest, dict) else None
        if (not isinstance(files, dict) or not files or manifest.get("origin") != "synthetic"
                or not isinstance(source_dataset, str) or source_dataset.replace("_", "-") != dataset.replace("_", "-")
                or _MANIFEST in files or len(members) != len(files) + 1 or set(members) != {*files, _MANIFEST}):
            raise ValueError("The fixture manifest must identify this dataset and each archive member exactly once")
        for name, digest in files.items():
            member = PurePosixPath(name)
            if member.is_absolute() or not member.parts or ".." in member.parts or member.as_posix() != name:
                raise ValueError("Unexpected relative path in the fixture manifest")
            contents = archive.read(name)
            if sha256(contents).hexdigest() != digest:
                raise ValueError("A synthetic source file differs from its fixture manifest")
            target = root / member
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)


def _write_selection(module, dataset: str, root: Path, output: Path, seed: int, origin: str,
                     minimum_yes_reports: int | None, civic_context: str | None,
                     reference_votes: int | None, emotion_target: int | None,
                     neutral_target: int | None, stratum_cap: int | None) -> None:
    # Only the GoEmotions rehearsal substitutes a smaller sample of neutral comments.
    options = {"neutral_target": module.REHEARSAL_NEUTRAL_TARGET} if (
        origin == "synthetic" and dataset == "goemotions"
    ) else {}
    if minimum_yes_reports is not None:
        options["minimum_yes_reports"] = minimum_yes_reports
    if civic_context is not None:
        options["context_policy"] = civic_context
    if reference_votes is not None:
        options["reference_votes"] = reference_votes
    if emotion_target is not None:
        options["emotion_target"] = emotion_target
    if neutral_target is not None:
        if type(neutral_target) is not int or neutral_target < 1:
            raise ValueError("The number of neutral comments must be a positive integer")
        # The rehearsal keeps its smaller draw. The study value is recorded below.
        options.setdefault("neutral_target", neutral_target)
    if stratum_cap is not None:
        options["stratum_cap"] = stratum_cap
    targets, questions, audit = module.select_inputs(root, seed, **options)
    if not targets or len({t["target_id"] for t in targets}) != len(targets):
        raise ValueError("A nonempty sample with unique target identifiers is required")
    if origin == "real" and (audit.get("synthetic") or any(
        t["cluster_id"].startswith(("fictional-", "t3_synthetic_")) for t in targets
    )):
        raise ValueError("The original corpus import received invented rehearsal data")
    if dataset == "goemotions":
        audit["production_targets"] = {
            "per_emotion": module.EMOTION_TARGET if emotion_target is None else emotion_target,
            "neutral": module.NEUTRAL_TARGET if neutral_target is None else neutral_target}
    with artifact(output) as out:
        write_record(out, {"dataset": dataset, "data_origin": origin, "targets": targets,
                           "questions": questions, "audit": audit})


def stage(dataset: str, operation: str, output: Path, archive: Path | None = None,
          seed: int = 20261121, *, root: Path | None = None, minimum_yes_reports: int | None = None,
          interview_plan: Path | None = None, civic_context: str | None = None,
          reference_votes: int | None = None, emotion_target: int | None = None,
          neutral_target: int | None = None, stratum_cap: int | None = None) -> None:
    """Run one import operation; the source type determines the sample rules and recorded origin."""
    if (root is not None and operation != "original") or (archive is not None and operation != "import"):
        raise ValueError("Use --root only for original imports and --archive only for rehearsal imports")
    if civic_context is not None and (dataset != "civic" or operation not in {"import", "original"}):
        raise ValueError("--civic-context applies only to Civic selection")
    if minimum_yes_reports is not None and (dataset != "civic" or operation not in {"import", "original"}):
        raise ValueError("--minimum-yes-reports applies only to Civic selection")
    if reference_votes is not None and (dataset != "goemotions" or operation not in {"import", "original"}):
        raise ValueError("--reference-votes applies only to GoEmotions selection")
    if emotion_target is not None and (dataset != "goemotions" or operation not in {"import", "original"}):
        raise ValueError("--emotion-target applies only to GoEmotions selection")
    if neutral_target is not None and (dataset != "goemotions" or operation not in {"import", "original"}):
        raise ValueError("--neutral-target applies only to GoEmotions selection")
    if stratum_cap is not None and (dataset != "persuasion" or operation not in {"import", "original"}):
        raise ValueError("--stratum-cap applies only to Persuasion selection")
    if interview_plan is not None and (dataset.replace("-", "_"), operation) != ("quali_trends", "fixture"):
        raise ValueError("An interview plan applies only to fictional Quali-Trends interviews")
    module = import_module("." + dataset.replace("-", "_"), __package__)
    if operation == "fixture":
        _write_fixture_archive(module, dataset, output, interview_plan)
    elif operation == "import":
        if archive is None:
            raise ValueError("Rehearsal import requires --archive")
        with tempfile.TemporaryDirectory() as directory:
            unpacked = Path(directory)
            _unpack_fixture(archive, dataset, unpacked)
            _write_selection(module, dataset, unpacked, output, seed, "synthetic", minimum_yes_reports, civic_context,
                             reference_votes, emotion_target, neutral_target, stratum_cap)
    elif operation == "original":
        # Real data stay out of the study until the preregistration is published.
        if release_gate() is None:
            raise ValueError(f"Original import refuses real data while {RELEASE_GATE_FIELD} in "
                             "R/collection_policy.dcf is empty; real data are used only after the "
                             "preregistration is published")
        if root is None or not root.is_dir():
            raise ValueError("Original import requires --root pointing to a local native dataset directory")
        if (root / _MANIFEST).exists():
            raise ValueError("A source directory with a rehearsal manifest cannot be imported as original")
        _write_selection(module, dataset, root, output, seed, "real", minimum_yes_reports, civic_context, reference_votes,
                         emotion_target, neutral_target, stratum_cap)
    else:
        raise ValueError(f"Unknown import operation {operation!r}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset")
    parser.add_argument("operation", choices=["fixture", "import", "original"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive", type=Path, help="Archive produced by the fixture operation")
    parser.add_argument("--root", "--source", type=Path, help="Local dataset root for original human data")
    parser.add_argument("--seed", type=int, default=20261121)
    parser.add_argument("--minimum-yes-reports", type=int, help="Civic code inclusion threshold")
    parser.add_argument("--interview-plan", type=Path, help="R roster of invented interview word counts")
    parser.add_argument("--civic-context", choices=("adjacent-reports", "distinct-dates"))
    parser.add_argument("--reference-votes", type=int, help="GoEmotions distinct raters needed for an emotion")
    parser.add_argument("--emotion-target", type=int, help="GoEmotions comments drawn per emotion at most")
    parser.add_argument("--neutral-target", type=int, help="GoEmotions neutral comments drawn from original data")
    parser.add_argument("--stratum-cap", type=int, help="Persuasion sentences per primary label and role at most")
    args = parser.parse_args()
    stage(args.dataset, args.operation, args.output, args.archive, args.seed, root=args.root,
          minimum_yes_reports=args.minimum_yes_reports, interview_plan=args.interview_plan, civic_context=args.civic_context,
          reference_votes=args.reference_votes, emotion_target=args.emotion_target,
          neutral_target=args.neutral_target, stratum_cap=args.stratum_cap)
