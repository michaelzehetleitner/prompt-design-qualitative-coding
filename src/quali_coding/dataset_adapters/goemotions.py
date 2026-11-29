"""Read the original GoEmotions rater rows, grouped by Reddit thread."""
from __future__ import annotations

from collections.abc import Iterator
from csv import DictReader
from pathlib import Path


_LABELS = "goemotions/data/emotions.txt"
_RATING_FILES = tuple(f"goemotions/data/full_dataset/goemotions_{i}.csv" for i in (1, 2, 3))
_METADATA = {"text", "id", "link_id", "parent_id", "rater_id", "example_very_unclear"}


def load_questions(root: Path) -> dict[str, dict]:
    emotions = (root / _LABELS).read_text(encoding="utf-8").splitlines()
    if len(emotions) != len(set(emotions)) or "neutral" not in emotions or "" in emotions:
        raise ValueError("Invalid GoEmotions emotion inventory")
    return {
        "emotions": {
            "text": "Which emotions apply to this comment?",
            "options": emotions,
            "selection": "multiple",
            "source": _LABELS,
        },
        "very_unclear": {
            "text": "Is the comment very unclear or difficult to label?",
            "options": ["False", "True"],
            "selection": "single",
            "source": "goemotions/README.md",
        },
    }


def iter_groups(root: Path, group_id: str | None = None) -> Iterator[dict]:
    questions = load_questions(root)
    emotions = questions["emotions"]["options"]
    threads: dict[str, dict[str, dict]] = {}
    comment_threads: dict[str, str] = {}
    for relative_path in _RATING_FILES:
        with (root / relative_path).open(encoding="utf-8", newline="") as stream:
            reader = DictReader(stream)
            if not (_METADATA | set(emotions)).issubset(reader.fieldnames or []):
                raise ValueError(f"Missing GoEmotions columns in {relative_path}")
            for row_number, row in enumerate(reader, 2):
                thread_id = row["link_id"]
                if group_id is not None and thread_id != group_id:
                    continue
                source = f"{relative_path}#row={row_number}"
                comment_id, rater_id = row["id"], row["rater_id"]
                if not all((thread_id, comment_id, rater_id)):
                    raise ValueError(f"Missing GoEmotions thread, comment or rater identifier at {source}")
                if comment_threads.setdefault(comment_id, thread_id) != thread_id:
                    raise ValueError(f"Conflicting GoEmotions thread at {source}")
                comments = threads.setdefault(thread_id, {})
                comment = comments.setdefault(comment_id, {
                    "id": comment_id,
                    "kind": "comment",
                    "text": row["text"],
                    "source": source,
                    "annotations": [],
                    "details": {"parent_id": row["parent_id"]},
                })
                if (comment["text"], comment["details"]["parent_id"]) != (row["text"], row["parent_id"]):
                    raise ValueError(f"Conflicting GoEmotions comment at {source}")
                if any(a["rater_id"] == rater_id for a in comment["annotations"]):
                    raise ValueError(f"Duplicate GoEmotions comment and rater at {source}")
                selected = [label for label in emotions if row[label] == "1"]
                unclear = row["example_very_unclear"]
                if unclear not in questions["very_unclear"]["options"] or any(
                    row[label] not in {"0", "1"} for label in emotions
                ):
                    raise ValueError(f"Invalid GoEmotions annotation at {source}")
                emotion_answer = {
                    "id": f"{rater_id}:emotions",
                    "question_id": "emotions",
                    "values": selected,
                    "reference": "individual",
                    "source": source,
                    "rater_id": rater_id,
                }
                if unclear == "True":
                    if selected:
                        emotion_answer["details"] = {"issue": "unclear_with_emotion_labels"}
                    else:
                        emotion_answer["values"] = None
                        emotion_answer["details"] = {"status": "unclear_abstention", "stored_values": []}
                comment["annotations"].extend((emotion_answer, {
                    "id": f"{rater_id}:very_unclear",
                    "question_id": "very_unclear",
                    "values": [unclear],
                    "reference": "individual",
                    "source": source,
                    "rater_id": rater_id,
                }))
    for thread_id, comments in threads.items():
        yield {"id": thread_id, "kind": "thread", "units": list(comments.values())}
