"""Link Quali-Trends transcripts to all available reference worksheets."""
from collections.abc import Iterator
from pathlib import Path

from quali_coding.codebook import load_contract
from quali_coding.extract import iter_interview_paths, transcript_from_docx
from quali_coding.human import load_human_reference

_WORKBOOKS = ("kodierung_konsens.xlsx", "kodierung_rater_a.xlsx", "kodierung_rater_b.xlsx")


def load_questions(root: Path) -> dict[str, dict]:
    contract = load_contract()
    return {
        f"{item['id']}/{aspect['id']}": {
            "text": f"{item['label']}: {aspect['question']}",
            "options": aspect["allowed_values"],
            "selection": "single",
            "details": {
                "scale": item["scale"],
                "values_with_optional_quote": aspect.get("missing_values", []),
                "contract_version": contract["contract_version"],
            },
        }
        for item in contract["items"]
        for aspect in contract["aspects"]
    }


def iter_groups(root: Path, group_id: str | None = None) -> Iterator[dict]:
    contract = load_contract()
    interviews = root / "interviews"
    training = interviews / "Trainingsinterviews"
    training_roster = frozenset(path.stem.split("_")[1] for path in iter_interview_paths(training, include_legacy=True))
    for folder in (interviews, training):
        for path in iter_interview_paths(folder, include_legacy=True):
            if group_id is not None and path.stem.split("_")[1] != group_id:
                continue
            transcript = transcript_from_docx(path)
            interview_id = transcript.interview_id
            annotations = []
            details = {
                "source_subset": "training" if folder == training else "main",
                "reference_sha256": {},
            }
            for filename in _WORKBOOKS:
                workbook = root / "gold" / filename
                reference = load_human_reference(
                    workbook, transcript=transcript, contract=contract,
                    interview_id=interview_id, allow_missing=True,
                    legacy_rater_a=filename == "kodierung_rater_a.xlsx",
                    training_roster=training_roster if folder == interviews and filename == "kodierung_rater_b.xlsx" else None,
                )
                origin = reference["reference_source"]
                reviewer = origin["reviewer"]
                if reference["questions"]:
                    details["reference_sha256"][f"gold/{filename}"] = origin["sha256"]
                if origin.get("interview_listed_without_rows"):
                    details.setdefault("references_without_rows", {})[reviewer] = f"gold/{filename}"
                if origin.get("interview_absent_from_metadata"):
                    details["issue"] = "interview_absent_from_workbook_metadata"
                for question in reference["questions"]:
                    question_id = f"{question['item_id']}/{question['aspect_id']}"
                    row_source = f"gold/{filename}#{question['source_sheet']}!{question['source_row']}"
                    answer = question["human_answer"]
                    quote = question["supporting_quote"]
                    annotation = {
                        "id": f"{reviewer}/{question_id}",
                        "question_id": question_id,
                        "values": [answer] if answer != "" else None,
                        "reference": "consensus" if reviewer == "konsens" else "individual",
                        "source": row_source,
                        "passages": [{"text": quote, "source": f"{row_source}:G"}] if quote.strip() else [],
                        "details": {"notes": question["notes"]},
                    }
                    if reviewer != "konsens":
                        annotation["rater_id"] = reviewer
                    if question.get("legacy_fields"):
                        annotation["details"]["issue"] = "legacy_reference_fields"
                        annotation["details"]["original_fields"] = question["legacy_fields"]
                    annotations.append(annotation)
            yield {
                "id": interview_id,
                "kind": "interview",
                "details": details,
                "units": [{
                    "id": interview_id,
                    "kind": "interview_excerpt",
                    "text": transcript.text,
                    "source": path.relative_to(root).as_posix(),
                    "details": {"source_sha256": transcript.source_sha256},
                    "annotations": annotations,
                }],
            }
