"""Read the Quali-Trends coding guide, interview excerpts and independent ratings."""

from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from quali_coding.codebook import load_contract
from quali_coding.dataset_adapters import quali_trends as native
from quali_coding.paths import CODEBOOK_DIR


ABSTENTION = "not enough information"
# Stands in the interview text where a passage that serves as a prompt example was cut.
PLACEHOLDER = "[text missing]"
_FIXTURE = "synthetic-quali-trends.json"
_HEADER = ["interview_id", "item_id", "item_label", "aspect_id", "aspect_label", "kodierung", "belegzitat", "notizen"]


def _verdict(value: str) -> str:
    return ABSTENTION if value.casefold() in {"missing", "keine angabe"} else value


_WORD = re.compile(r"\w+")
_ELLIPSIS = re.compile(r"…|\.\.\.")
# The guide quotes interviews with small edits: a filler word left out or a word changed.
_MAX_EDIT_WORDS = 3
_MIN_MATCHED = 0.9


def locate_passage(passage: str, text: str) -> tuple[int, int] | None:
    """Character span of a quoted passage in the interview, or None if it cannot be placed reliably.

    Words are compared ignoring case, spacing and punctuation. Both ends must match, at least 90% of
    the quoted words must be found in order, gaps are at most three words except at an ellipsis in
    the quotation, and the longest matching run must occur only once in the interview.
    """
    found = list(_WORD.finditer(text))
    words = [m.group().casefold() for m in found]
    quoted = [w.casefold() for w in _WORD.findall(passage)]
    if not quoted:
        return None
    skips = {len(_WORD.findall(passage[:m.start()])) for m in _ELLIPSIS.finditer(passage)}
    runs = [b for b in SequenceMatcher(None, words, quoted, autojunk=False).get_matching_blocks() if b.size]
    if (not runs or runs[0].b != 0 or runs[-1].b + runs[-1].size != len(quoted)
            or sum(b.size for b in runs) < _MIN_MATCHED * len(quoted)):
        return None
    for before, after in zip(runs, runs[1:]):
        in_text, in_quote = after.a - before.a - before.size, after.b - before.b - before.size
        if max(in_text, in_quote) > _MAX_EDIT_WORDS and not (in_quote == 0 and after.b in skips):
            return None
    longest = max(runs, key=lambda b: b.size)
    run = quoted[longest.b:longest.b + longest.size]
    if sum(words[i:i + len(run)] == run for i in range(len(words) - len(run) + 1)) != 1:
        return None
    return found[runs[0].a].start(), found[runs[-1].a + runs[-1].size - 1].end()


def cut_spans(text: str, spans: list[tuple[int, int]]) -> tuple[str, int, int]:
    """Replace each span by the placeholder, merging overlapping spans; return text, spans and words cut."""
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    pieces, last, words = [], 0, 0
    for start, end in merged:
        pieces += [text[last:start], PLACEHOLDER]
        words += len(text[start:end].split())
        last = end
    return "".join(pieces) + text[last:], len(merged), words


def _questions(synthetic: bool) -> tuple[list[dict], list[dict]]:
    if synthetic:
        return json.loads((CODEBOOK_DIR / "rehearsal/quali-trends.json").read_text(encoding="utf-8")), []
    book = json.loads((CODEBOOK_DIR / "study" / "quali-trends.json").read_text(encoding="utf-8"))
    questions = []
    passages = []
    for task in book["tasks"]:
        aspect, topic = task["id"].split("-", 1)
        options = [o["code"] for o in task["options"] if _verdict(o["code"]) != ABSTENTION]
        anchors = [o["definition"]["text"] for o in task["options"] if o["definition"]]
        rules = [rule["text"] for rule in task["rules"] if rule["source"]["file"].endswith(".docx")]
        rules.append('Für „keine Angabe“ und „Missing“ lautet die Antwort „not enough information“.')
        examples = []
        if aspect == "kontextabhaengigkeit":
            entry = task["reference_examples"][0]
            # The shared manual example uses the value 1, which maps to "Ja".
            if not re.search(r"=\s*1\s*\(ID\s*\d+\b", entry["text"]):
                raise ValueError("The printed value of the shared course-dependence example changed")
            verdict = "Ja"
        else:
            entry = task["examples"][0]
            verdict = _verdict(entry["expected"]["kodierung"])
        example_text = entry["input"]
        if not example_text.strip() or re.search(r"\(\s*ID\s*\d+", example_text):
            raise ValueError("Missing or unclean Quali-Trends example text")
        source, = {str(int(i)) for i in re.findall(r"\bID\s*(\d+)\b", entry["text"])}
        passages.append({"question_id": f"{topic}/{aspect}", "interview_id": source, "text": example_text})
        examples.append({"text": example_text, "verdict": verdict})
        if any(example["verdict"] not in [*options, ABSTENTION] for example in examples):
            raise ValueError(f"Example with unknown code in {task['id']}")
        questions.append({
            "id": f"{topic}/{aspect}", "topic": topic, "label": task["label"],
            "question": task["question"]["text"], "definition": task["target_definition"]["text"],
            "options": options, "option_descriptions": anchors, "examples": examples, "rules": rules,
        })
    if len(questions) != 33 or len({q["id"] for q in questions}) != 33 or len({q["topic"] for q in questions}) != 11:
        raise ValueError("Expected 33 Quali-Trends questions for 11 topics")
    return questions, passages


def select_inputs(root: Path, seed: int) -> tuple[list[dict], list[dict], dict]:
    """Use all interviews with the prompt examples cut out. Rater A for all, rater B where it exists."""
    synthetic = (root / _FIXTURE).exists()
    questions, passages = _questions(synthetic)
    options = {q["id"]: {*q["options"], ABSTENTION} for q in questions}
    targets = []
    stale = []
    abstentions = Counter()
    for group in native.iter_groups(root):
        key = group["id"]
        # The training interviews (outside the main subset) have no rater B; their consensus sheet is not used.
        with_b = group["details"]["source_subset"] == "main"
        if group["details"].get("issue") == "interview_absent_from_workbook_metadata":
            stale.append(key)
        unit, = group["units"]
        ratings = {"rater_a": {}, "rater_b": {}}
        for ann in unit["annotations"]:
            if ann["reference"] == "consensus":
                continue
            if ann["reference"] != "individual" or ann.get("rater_id") not in ratings:
                raise ValueError("An interview has an unexpected reference source")
            qid = ann["question_id"]
            raw = ann["values"]
            if not raw or len(raw) != 1 or _verdict(raw[0]) not in options[qid]:
                raise ValueError(f"Invalid or absent judgment for {key}/{qid}")
            rater = ann["rater_id"]
            value = _verdict(raw[0])
            if qid in ratings[rater]:
                raise ValueError(f"Duplicate judgment for {key}/{rater}/{qid}")
            ratings[rater][qid] = value
            abstentions[rater] += value == ABSTENTION
        if set(ratings["rater_a"]) != options.keys() or set(ratings["rater_b"]) != (options.keys() if with_b else set()):
            raise ValueError(f"Expected complete rater A and {'complete' if with_b else 'no'} rater B for interview {key}")
        if not unit["text"].strip():
            raise ValueError(f"Empty interview {key}")
        targets.append({
            "dataset": "quali-trends", "cluster_id": key, "target_id": key, "text": unit["text"],
            "references": ratings["rater_a"], "references_b": ratings["rater_b"] if with_b else None,
        })
    ids = {t["target_id"] for t in targets}
    if len(ids) != len(targets):
        raise ValueError("Duplicate Quali-Trends interview")
    # Some guide examples come from interviews that are not in the data; nothing to cut there.
    spans, lost = {}, []
    for passage in passages:
        if passage["interview_id"] in ids:
            target, = (t for t in targets if t["target_id"] == passage["interview_id"])
            span = locate_passage(passage["text"], target["text"])
            if span is None:
                lost.append(f"{passage['question_id']} (interview {passage['interview_id']})")
            spans.setdefault(target["target_id"], set()).add(span)
    if lost:
        raise ValueError("Example passages not found reliably in their interview: " + ", ".join(sorted(set(lost))))
    cut = {"passages": 0, "words": 0, "shares": []}
    for target in targets:
        if target["target_id"] in spans:
            original = target["text"]
            target["text"], n, words = cut_spans(original, list(spans[target["target_id"]]))
            cut["passages"] += n
            cut["words"] += words
            cut["shares"].append(words / len(original.split()))
    audit = {
        "dataset": "quali-trends", "synthetic": synthetic, "seed": seed,
        "selected_targets": len(targets), "selected_clusters": len(ids), "selected_threads": len(ids),
        "cluster_unit": "interview", "interviews": len(targets),
        "interviews_with_rater_b": sum(t["references_b"] is not None for t in targets),
        "example_passages_cut": cut["passages"], "example_words_cut": cut["words"],
        "example_interviews_cut": len(cut["shares"]),
        "example_share_cut_min": min(cut["shares"], default=None),
        "example_share_cut_max": max(cut["shares"], default=None),
        "example_passages_without_interview": len({(p["interview_id"], p["text"]) for p in passages
                                                   if p["interview_id"] not in ids}),
        "topics": len({q["topic"] for q in questions}), "questions": len(questions),
        "references": {"primary": "rater A", "supplement": "rater B"},
        "judgments_rater_a": len(targets) * len(questions),
        "judgments_rater_b": sum(t["references_b"] is not None for t in targets) * len(questions),
        "human_abstentions": dict(abstentions), "main_with_stale_roster": len(stale),
        "guide": "October 2026 guide and rating contract.",
        "examples": (
            "Synthetic substitutes for participant quotations, preserving the first example's target value; not cut."
            if synthetic else "First manual example per coding question, with its printed target value."
        ),
        "shared_examples": {
            "course_dependence": "One shared example of Ja across the 11 course-dependence questions.",
        },
    }
    return targets, questions, audit


def _write_interview(path: Path, text: str) -> None:
    """Write an openable, deterministic, text-only synthetic Word file."""
    contents = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in text.splitlines())
            + "</w:body></w:document>",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "x") as doc:
        for name, part in contents.items():
            doc.writestr(ZipInfo(name), part.encode("utf-8"), compress_type=ZIP_DEFLATED)


def generate_source(root: Path, *, interview_plan: Path | None = None) -> None:
    """Create fictional DOCX transcripts and matching source-format rater workbooks."""
    from .synthetic_interview import interview_lengths, make_interview
    from .synthetic_xlsx import write_xlsx

    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"Expected an empty synthetic dataset directory: {root}")
    contract = load_contract()
    main = [str(i) for i in range(8001, 8025)]
    training = [str(i) for i in range(8101, 8111)]
    sheets = {reviewer: [_HEADER] for reviewer in ("rater_a", "rater_b", "konsens")}
    lengths = interview_lengths(interview_plan)
    for number, (key, length) in enumerate(zip([*main, *training], lengths, strict=True)):
        folder = root / "interviews"
        if key in training:
            folder /= "Trainingsinterviews"
        text, spoken = make_interview(number, length, contract)
        for i, item in enumerate(contract["items"]):
            for j, aspect in enumerate(contract["aspects"]):
                options = aspect["allowed_values"]
                # If the excerpt lacks evidence for this judgment, both raters
                # use its native missing value, including all unmentioned topics.
                verdict = spoken.get(item["id"], {}).get(aspect["id"], options[-1])
                for reviewer in (("rater_a", "konsens") if key in training else ("rater_a", "rater_b")):
                    answer = verdict
                    if reviewer == "rater_b" and verdict != options[-1] and (number + 3 * i + j) % 7 == 0:
                        answer = options[(options.index(verdict) + 1) % len(options)]
                    sheets[reviewer].append([key, item["id"], item["label"], aspect["id"],
                                             aspect["label"], answer, "", ""])
        _write_interview(folder / f"ID_{key}_extrahiert.docx", text)
    (root / "gold").mkdir()
    for reviewer, rows in sheets.items():
        meta = [
            ["reviewer", reviewer], ["contract_version", contract["contract_version"]],
            ["schema_version", contract["schema_version"]], ["interviews", ", ".join(training)],
        ]
        write_xlsx(root / "gold" / f"kodierung_{reviewer}.xlsx", {"Meta": meta, "Kodierung": rows})
    (root / _FIXTURE).write_text('{"origin":"generated","contains_participant_quotations":false}\n', encoding="utf-8")
