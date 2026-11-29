"""Synthetic native GoEmotions inputs and selection of examples and evaluation comments."""
from __future__ import annotations

import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from quali_coding.dataset_adapters import goemotions as native
from quali_coding.paths import CODEBOOK_DIR
from quali_coding.preregistration.collection_policy import integer_setting


EXAMPLE_MIN_RATERS = 2
REFERENCE_VOTES = integer_setting("GoEmotions-Votes-For-An-Emotion")
EMOTION_TARGET = integer_setting("GoEmotions-Comments-Per-Emotion")
NEUTRAL_TARGET = integer_setting("GoEmotions-Neutral-Comments")
REHEARSAL_NEUTRAL_TARGET = 8
# The value of a human abstention in the score files, the same as the model's answer "not enough information".
HUMAN_ABSTENTION = "not enough information"


# Invented comments for the rehearsal. None are copied from the human-rated corpus.
# Entries are (example candidate, evaluation comment, second evaluation comment).
_FICTIONAL_TEXTS = {
    "admiration": ("That intricate carving must have taken real skill.", "Your tiny clock actually keeps time!", "You arranged the whole piece by ear? Amazing work."),
    "amusement": ("The dog tried to sign the delivery slip.", "I laughed when the tiny curtain fell off.", "I am still chuckling about that upside-down sign."),
    "anger": ("They tore up the list after we signed it. I am furious.", "I am livid that you opened those letters.", "They threw away the finished work on purpose. I am fuming."),
    "annoyance": ("That little drip is getting on my nerves.", "The notice popped up again. Ugh.", "I wish that rattle would stop."),
    "approval": ("Yes, that change makes sense to me.", "I would vote for that layout too.", "I think the revised schedule is fair."),
    "caring": ("Take my umbrella. I can wait here.", "I saved some dinner for you in case you get back late.", "Let me carry that while your arm heals."),
    "confusion": ("How can both departures use the same track at once?", "I cannot tell which arrow belongs to this box.", "These two instructions seem to cancel each other out."),
    "curiosity": ("What makes the glass change color in sunlight?", "I wonder how the clock gets wound.", "How did the library choose those particular stamps?"),
    "desire": ("I would love a quiet room with a window.", "I really want a turn at the pottery wheel.", "I wish I could stay for the final song."),
    "disappointment": ("I expected the lantern to light up and it just sat there.", "The ending fell flat for me after such a great opening.", "I had hoped for more than a photo of the exhibit."),
    "disapproval": ("I cannot support charging extra for that seat.", "That seems like a poor way to treat volunteers.", "Skipping the safety check was a bad decision."),
    "disgust": ("The smell from that jar made me gag.", "That slimy film on the cup turns my stomach.", "The sight of those spoiled leftovers made me recoil."),
    "embarrassment": ("I waved back before noticing they meant the person behind me.", "My face went red when I realized the microphone was still on.", "I wish nobody had heard me call the host by the wrong name."),
    "excitement": ("The tickets arrived and I can hardly sit still!", "Only two more sleeps until the launch!", "I am bouncing around waiting for the curtain to rise."),
    "fear": ("I heard footsteps in the dark and froze.", "That creak outside my tent scared me.", "I am frightened by how fast the water is rising."),
    "gratitude": ("Thank you for bringing the spare key.", "I really appreciate the ride home.", "You stayed to help stack all those chairs. Thank you."),
    "grief": ("I miss him every time I pass his empty chair.", "Packing her old records brought the loss back all at once.", "My heart aches when I see his coat by the door."),
    "joy": ("I am so happy the little tree finally blossomed.", "I could not stop smiling on the walk home.", "Seeing all our friends together made my day."),
    "love": ("I adore that little old cat.", "You mean the world to me, even on ordinary days.", "I love our quiet mornings together."),
    "nervousness": ("My hands shake a little before my name is called.", "I keep rehearsing what to say when the door opens.", "My stomach flutters while I wait for the announcement."),
    "optimism": ("I think we can still turn this around.", "The first shoots give me hope for a good harvest.", "I have a good feeling about the next rehearsal."),
    "pride": ("I built the bench myself and I am proud of it.", "It feels good to see my first quilt hanging there.", "I taught myself the whole piece and finally played it cleanly."),
    "realization": ("Oh, the blue marks are the old route!", "Now I see why the measurements were one row off.", "It just clicked that the note refers to yesterday."),
    "relief": ("The missing dog is home. I can breathe again.", "What a weight off my mind to find the keys.", "The lights came back on before the battery died. Phew."),
    "remorse": ("I regret leaving without helping you clean up.", "I feel awful about taking credit for your idea.", "I should have listened before I replied so sharply."),
    "sadness": ("I felt low after everyone went home.", "I felt blue on the long walk back from the station.", "It makes me sad that the garden is closing."),
    "surprise": ("I did not expect a brass band behind that door!", "Wait, the little box was a camera all along?", "I nearly jumped when a flag sprang from the book."),
}


def _definitions(fictional: bool) -> dict[str, str]:
    if fictional:
        return json.loads((CODEBOOK_DIR / "rehearsal/goemotions.json").read_text(encoding="utf-8"))
    path = CODEBOOK_DIR / "study" / "goemotions.json"
    task = json.loads(path.read_text(encoding="utf-8"))["tasks"][0]
    return {o["code"]: o["definition"]["text"] for o in task["options"] if o["code"] != "neutral"}


def generate_source(root: Path) -> None:
    """Write invented rater rows in the original release layout into a fresh dataset root."""
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"Synthetic fixture needs an empty dataset directory: {root}")
    data = root / "goemotions" / "data"
    full = data / "full_dataset"
    full.mkdir(parents=True)
    labels = [*_definitions(True), "neutral"]
    (data / "emotions.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")
    fields = ["text", "id", "author", "subreddit", "link_id", "parent_id", "created_utc",
              "rater_id", "example_very_unclear", *labels]
    rows: list[dict] = []

    def comment(key: str, thread: int, text: str, votes: list[tuple], unclear_rater=None) -> None:
        link = f"t3_synthetic_{thread:02d}"
        for i, vote in enumerate(votes):
            rows.append({
                "text": text, "id": key, "author": "fictional", "subreddit": "fixture",
                "link_id": link, "parent_id": link, "created_utc": 0,
                "rater_id": f"r{i+1}", "example_very_unclear": i == unclear_rater,
                **{label: int(label in vote) for label in labels},
            })

    for i, emotion in enumerate(labels[:-1]):
        example, first, second = _FICTIONAL_TEXTS[emotion]
        n_example = 2 if emotion == "grief" else 5
        comment(f"example-{emotion}", i % 9, example, [(emotion,)] * n_example)
        comment(f"first-{emotion}", (i+1) % 9, first, [(emotion,)] * 3 + [("neutral",)])
        comment(f"second-{emotion}", (i+2) % 9, second, [(emotion,)] * 3 + [()])
    comment("example-tie-joy", 6, "Today has been a delight from the start.", [("joy",)] * 5)
    comment("lower-count-joy", 7, "That made my afternoon!", [("joy",)] * 3)
    for i in range(12):
        comment(f"neutral-{i}", i % 9, f"The meeting begins at {i+1} o'clock.", [("neutral",)] * 3)
    comment("unclear", 1, "It went about as expected, I guess.", [("joy",)] * 3 + [()], unclear_rater=3)
    comment("unclear-unanimous", 4, "The occasion was something else.", [("joy",)] * 6, unclear_rater=0)
    comment("several-emotions", 2, "That was wonderfully unexpected!", [("joy", "surprise")] * 3)
    comment("too-few-votes", 3, "I suppose it might be interesting.", [("curiosity",)] * 2 + [("joy",)])
    for i in range(3):
        with (full / f"goemotions_{i+1}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows[i::3])


def _comment_pools(root: Path, labels: list[str], reference_votes: int):
    """Classify native votes once, retaining uncertainty and example eligibility separately."""
    comments = {}
    example_candidates = defaultdict(list)
    strata = defaultdict(list)
    excluded = Counter()
    for thread in native.iter_groups(root):
        for unit in thread["units"]:
            key = unit["id"]
            comments[key] = (thread["id"], unit["text"])
            annotations = unit["annotations"]
            ratings = [a["values"] or [] for a in annotations if a["question_id"] == "emotions"]
            if any(a["values"] == ["True"] for a in annotations if a["question_id"] == "very_unclear"):
                excluded["very_unclear"] += 1
                continue
            # The native reader rejects duplicate (comment, rater) rows.
            if len(ratings) >= EXAMPLE_MIN_RATERS and len(ratings[0]) == 1:
                first = ratings[0][0]
                if first != "neutral" and all(v == [first] for v in ratings):
                    example_candidates[first].append((len(ratings), key))
            counts = Counter(label for vote in ratings for label in vote)
            present = [label for label in labels if counts[label] >= reference_votes]
            if len(present) == 1:
                strata[present[0]].append(key)
            elif not present and counts["neutral"] >= reference_votes:
                strata["neutral"].append(key)
            else:
                excluded["multiple_qualifying_emotions" if present else "insufficient_votes"] += 1
    return comments, example_candidates, strata, excluded


def _choose_examples(labels, definitions, comments, example_candidates, rng):
    """Choose the maximum-rater unanimous examples before sampling any evaluation text."""
    examples = {}
    questions = []
    for label in labels:
        candidates = example_candidates[label]
        if not candidates:
            raise ValueError(f"No unanimous example with enough distinct raters for {label}.")
        most = max(count for count, _ in candidates)
        tied = sorted(key for count, key in candidates if count == most)
        selected = rng.choice(tied)
        examples[label] = selected
        questions.append({"id": label, "definition": definitions[label], "example": comments[selected][1]})
    return examples, questions


def _references(label: str, labels: list[str]) -> dict[str, str]:
    """Human codes of one selected comment: Yes for its emotion, No for the others.

    A neutral comment gives no basis for any emotion, so its human code is an abstention for every emotion.
    """
    if label == "neutral":
        return {emotion: HUMAN_ABSTENTION for emotion in labels}
    return {emotion: "Yes" if emotion == label else "No" for emotion in labels}


def select_inputs(
    root: Path, seed: int, *, neutral_target: int = NEUTRAL_TARGET, emotion_target: int = EMOTION_TARGET,
    reference_votes: int = REFERENCE_VOTES,
) -> tuple[list[dict], list[dict], dict]:
    """Select one training example per emotion first, then draw the seeded evaluation sample."""
    if min(neutral_target, emotion_target) <= 0:
        raise ValueError("Sample sizes must be positive.")
    if type(reference_votes) is not int or reference_votes < 1:
        raise ValueError("The number of votes for an emotion must be a positive integer")
    labels = [x for x in native.load_questions(root)["emotions"]["options"] if x != "neutral"]
    comments, candidates, strata, excluded = _comment_pools(root, labels, reference_votes)
    fictional = bool(comments) and all(thread.startswith("t3_synthetic_") for thread, _ in comments.values())
    definitions = _definitions(fictional)
    if set(labels) != definitions.keys():
        raise ValueError("Native GoEmotions emotion labels differ from the study codebook.")

    rng = random.Random(seed)
    examples, questions = _choose_examples(labels, definitions, comments, candidates, rng)
    excluded_examples = set(examples.values())
    targets = []
    eligible_counts = {}
    selected_counts = {}
    for label in [*labels, "neutral"]:
        pool = sorted(set(strata[label]) - excluded_examples)
        cap = neutral_target if label == "neutral" else emotion_target
        if label == "neutral" and len(pool) < cap:
            raise ValueError(f"Neutral pool has {len(pool)} eligible comments, below the required {cap}.")
        selected = rng.sample(pool, cap) if len(pool) > cap else pool
        eligible_counts[label] = len(pool)
        selected_counts[label] = len(selected)
        for key in selected:
            cluster_id, text = comments[key]
            targets.append({
                "dataset": "goemotions", "cluster_id": cluster_id, "target_id": key, "text": text,
                "references": _references(label, labels),
            })

    audit = {
        "source_comments": len(comments), "example_ids": examples, "seed": seed,
        "example_min_raters": EXAMPLE_MIN_RATERS, "reference_votes": reference_votes,
        "emotion_target": emotion_target, "neutral_target": neutral_target,
        "eligible_after_examples": eligible_counts, "selected_by_stratum": selected_counts,
        "excluded_before_example_removal": dict(excluded),
        "examples_removed_from_eligible": sum(len(ids) for ids in strata.values()) - sum(eligible_counts.values()),
        "selected_targets": len(targets), "selected_threads": len({t["cluster_id"] for t in targets}),
    }
    return targets, questions, audit
