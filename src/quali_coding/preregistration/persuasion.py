"""Select role-specific Persuasion for Good sentences and construct past-only context."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from itertools import groupby
import json
from hashlib import sha256
from pathlib import Path
import random
import re

from study_common.coder_common import sha256_json
from quali_coding.dataset_adapters import persuasion_for_good as native
from quali_coding.dataset_adapters._xlsx import iter_xlsx_rows
from quali_coding.paths import CODEBOOK_DIR, DATA_DIR
from quali_coding.preregistration.collection_policy import integer_setting
from quali_coding.preregistration.synthetic_xlsx import write_xlsx


STRATUM_CAP = integer_setting("Persuasion-Sentences-Per-Label")
ROLES = ("persuader", "persuadee")
# The value of a human abstention in the score files, the same as the model's answer "not enough information".
HUMAN_ABSTENTION = "not enough information"
_EXAMPLE_DIALOGUE_COUNT = 7
_EXAMPLE_DIALOGUE_FILE = "persuasion-exclusions.sha256"
_FICTIONAL_EXCLUSIONS = tuple(f"fictional-excluded-{i}" for i in range(1, _EXAMPLE_DIALOGUE_COUNT + 1))
_FIXTURE_MARKER = "Fictional Persuasion rehearsal corpus, version 1"
# The codebook names these four codes without a definition. The definitions are the study team's.
_ADDED_DEFINITIONS = {
    "greeting": "The speaker opens the exchange by greeting the other person.",
    "closing": "The speaker indicates that the exchange is ending or says farewell.",
    "acknowledgement": "The speaker briefly signals receipt or understanding of a preceding statement.",
    "you-are-welcome": "The speaker responds to an expression of thanks by acknowledging it.",
}

_EVALUATION_LINES = {
    "logical-appeal": ("Pooling our coins will cover a full delivery.", "The grant doubles your gift, which makes the total larger."),
    "emotion-appeal": ("Imagine their delight at seeing the new reading room.", "Think how lonely those children feel on a wet afternoon."),
    "credibility-appeal": ("The council reviewed every receipt in the fund.", "An accredited inspector signed off on its accounts."),
    "foot-in-the-door": ("Try one penny first and see if you want to go further.", "Could you begin with the smallest coin and consider more later?"),
    "self-modeling": ("I sent my pocket change to the campaign this morning.", "I signed up to give two pounds myself."),
    "personal-story": ("When I volunteered last June, we had to turn children away.", "My grandfather learned to read at one of these centres."),
    "donation-information": ("The treasurer forwards the gifts on the first of each month.", "Money from our collection buys paper for the classes."),
    "source-related-inquiry": ("Do you know what our reading club does?", "Have you heard of the neighbourhood reading scheme?"),
    "task-related-inquiry": ("Can you see the instructions at the top of the page?", "Did you read the paragraph about our task?"),
    "personal-related-inquiry": ("Which activities do you like doing after work?", "Did anyone in your family teach you to read?"),
    "proposition-of-donation": ("Would you give some of your reward to the club?", "Might you make a gift to the reading scheme?"),
    "ask-donation-amount": ("What figure shall I enter for your gift?", "How much of the reward are you willing to share?"),
    "confirm-donation": ("Do I have your gift down as three pounds?", "Is twenty pence your final contribution?"),
    "ask-donate-more": ("Is there room for one extra penny above that pledge?", "Would you consider doubling the amount you mentioned?"),
    "positive-to-inquiry": ("Yes, I do like helping with events like these.", "Certainly, I have helped with a collection before."),
    "negative-to-inquiry": ("No, I do not belong to a book club.", "No, I have never taken part in this activity."),
    "neutral-to-inquiry": ("I cannot recall if I saw the posters.", "Perhaps I read the notice, but I cannot be certain."),
    "comment-partner": ("Your point about transport explains the need for a mobile library.", "What you said about your school fits our club's experience."),
    "thank": ("I am grateful that you took time to answer.", "Many thanks for listening to my explanation."),
    "you-are-welcome": ("You are most welcome.", "Helping you with that was no trouble at all."),
    "ask-not-donate-reason": ("What is holding you back from a gift?", "Could you share the reason you chose against giving?"),
    "greeting": ("Hello there, welcome to the chat.", "Good evening to you."),
    "closing": ("I will sign off now.", "That is all from me, take care."),
    "acknowledgement": ("I take your point.", "Right, I see what you mean."),
    "praise-user": ("You have a thoughtful way of approaching this.", "It was generous of you to offer your time."),
    "off-task": ("The old clock on the wall runs slow.", "My neighbour painted her gate green."),
    "ask-org-info": ("How long has the reading club operated?", "Who founded this scheme?"),
    "ask-donation-procedure": ("How do I send in my pledge?", "Does the payment come out of the reward automatically?"),
    "agree-donation": ("I have decided to give something.", "You can count on a gift from me."),
    "disagree-donation": ("I will not be giving today.", "I have decided against a gift here."),
    "disagree-donation-more": ("My current pledge is the most I can manage.", "I cannot go higher than what I offered."),
    "provide-donation-amount": ("Please take thirty pence.", "I can offer two pounds."),
    "positive-reaction-to-donation": ("It sounds like a sensible use of a small gift.", "I like the idea of supporting these readers."),
    "neutral-reaction-to-donation": ("I have no strong feeling about supporting the club.", "A gift has benefits, though I can also see drawbacks."),
    "negative-reaction-to-donation": ("I do not feel comfortable directing payments through a club.", "This approach to donations sounds wasteful."),
    "ask-persuader-donation-intention": ("Will you give any of your reward to them?", "Is a gift from you part of the collection?"),
}


def _questions(fictional: bool) -> list[dict]:
    if fictional:
        questions = json.loads((CODEBOOK_DIR / "rehearsal/persuasion-for-good.json").read_text(encoding="utf-8"))
        for question in questions:
            if question["definition"] is None:
                question["definition"] = _ADDED_DEFINITIONS[question["label"]]
        return questions
    codebook = json.loads((CODEBOOK_DIR / "study/persuasion-for-good.json").read_text(encoding="utf-8"))
    questions = []
    for task in codebook["tasks"]:
        role = task["id"].removesuffix("-label")
        for option in task["options"]:
            label = option["code"]
            if label == "other":
                continue
            original = option.get("definition")
            definition = original["text"] if original else _ADDED_DEFINITIONS[label]
            rules = [rule["text"] for rule in option["rules"]]
            # These inline illustrations are separate from the designated first positive
            # example. Remove them in every condition and keep the original coding criteria.
            omissions = []
            if label in {"positive-to-inquiry", "neutral-to-inquiry", "negative-to-inquiry"}:
                definition, count = re.subn(r", such as ‘have you donated before\?’.*?‘do you have kids’[,\.]?",
                                            ".", definition)
                if count != 1:
                    raise ValueError(f"Expected the embedded inquiry examples in {role}:{label}")
                omissions.append("illustrative preceding questions within the source definition")
            if label == "foot-in-the-door":
                definition, marker, _ = definition.partition("  For instance,")
                criterion, counterexample, _ = rules[0].partition(",  e.g. the sentence")
                if not marker or not counterexample:
                    raise ValueError("Expected the inline illustration and counterexample for foot-in-the-door")
                definition = definition.rstrip(".") + "."
                rules[0] = criterion + "."
                omissions.extend(["inline illustration in definition", "inline counterexample in rule"])
            example = option["examples"][0]
            if example["kind"] == "counterexample" or label not in example["expected"]["labels"]:
                raise ValueError(f"Unexpected first codebook example for {role}:{label}")
            question = {
                "id": f"{role}:{label}", "label": label, "role": role,
                "definition": definition,
                "definition_source": original["source"] if original else "study team addition",
                "example": example["input"],
                "example_source": example["source"],
                "rules": rules, "omitted_illustrations": omissions,
            }
            questions.append(question)
    return questions


def generate_source(root: Path) -> None:
    """Create a native-layout annotated workbook containing only invented dialogue text."""
    rows = [[_FIXTURE_MARKER, "B2", "B4", "Turn", "Unit", "er_label_1", "ee_label_1",
             "er_label_2", "ee_label_2"]]
    # (role, turn number, sentence, primary label, optional secondary label)
    conversations = {
        "fictional-dialogue-one": [
            (0, 0, "Welcome to our library fundraiser.", "greeting", ""),
            (0, 0, "Would you like to contribute today?", "proposition-of-donation", ""),
            (1, 0, "I might if I knew a bit more.", "neutral-reaction-to-donation", ""),
            (1, 0, "How will the books reach readers?", "ask-donation-procedure", ""),
            (0, 1, "The book bus visits the village on Fridays.", "donation-information", ""),
            (1, 1, "In that case count me in for a pound.", "agree-donation", "provide-donation-amount"),
            (0, 2, "That is very kind of you.", "thank", "praise-user"),
            (1, 2, "The kettle is boiling.", "other", ""),
        ],
        "fictional-dialogue-two": [
            (0, 0, "How is your morning going?", "greeting", ""),
            (1, 0, "Fairly quietly so far.", "neutral-to-inquiry", ""),
            (0, 1, "Could you spare part of your allowance for seedlings?", "proposition-of-donation", ""),
            (1, 1, "Who runs the nursery?", "ask-org-info", ""),
            (0, 2, "Our local horticultural society inspects it.", "credibility-appeal", ""),
            (1, 2, "I would prefer to save the money today.", "disagree-donation", ""),
            (0, 3, "I understand your answer.", "acknowledgement", ""),
            (0, 3, "Have you seen one of these fundraisers in the village before?", "source-related-inquiry", ""),
            (1, 3, "Yes, I took part last year as well.", "positive-to-inquiry", ""),
        ],
        "fictional-dialogue-three": [
            (0, 0, "Shall we begin?", "greeting", ""),
            (1, 0, "I am ready.", "acknowledgement", ""),
            (0, 1, "I have already given two coins to the bridge fund.", "self-modeling", ""),
            (1, 1, "I can put a coin in too.", "agree-donation", "provide-donation-amount"),
            (0, 2, "Is one coin the final amount?", "confirm-donation", ""),
            (1, 2, "Yes, one coin is correct.", "confirm-donation", ""),
            (0, 3, "Could you make that two coins?", "ask-donate-more", ""),
            (1, 3, "One coin is my limit for today.", "disagree-donation-more", ""),
            (0, 4, "I need to turn this page.", "other", ""),
        ],
    }
    # Give both reference classes to every scored label and keep positive references
    # in multiple dialogues so a planted abstention cannot trivially erase a rare code.
    rehearsal_questions = _questions(True)
    for i in range(2):
        turns = []
        for role_code, role in enumerate(ROLES):
            qs = [q for q in rehearsal_questions if q["role"] == role]
            for turn, question in enumerate(qs):
                label = question["label"]
                variants = _EVALUATION_LINES[label]
                if role == "persuadee" and label == "confirm-donation":
                    variants = ("That amount for my donation is correct.", "Yes, I confirm my gift of twenty pence.")
                turns.append((role_code, turn, variants[i], label, ""))
        conversations[f"fictional-dialogue-label-coverage-{i + 1}"] = sorted(turns, key=lambda x: (x[1], x[0]))
    for i, excluded in enumerate(_FICTIONAL_EXCLUSIONS, 1):
        conversations[excluded] = [(0, 0, f"Withheld fictional line number {i}.", "greeting", "")]
    for dialogue, turns in conversations.items():
        for role, turn, sentence, primary, secondary in turns:
            labels = [primary, "", secondary, ""] if role == 0 else ["", primary, "", secondary]
            rows.append(["", dialogue, str(role), str(turn), sentence, *labels])
    write_xlsx(root / native._FILE, {native._SHEET: rows})


def _units_with_context(group: dict) -> Iterator[tuple[dict, dict]]:
    """Retain workbook order. Only adjacent rows with matching role and turn form one message."""
    history = {}
    completed = 0
    key = lambda unit: (unit["details"]["role"], unit["details"]["turn"])
    for (role, _), units in groupby(group["units"], key):
        previous = [{"role": speaker, "text": text}
                    for _, speaker, text in sorted(history.values())]
        prefix = "(earlier messages not shown)" if completed > len(previous) else "(start of conversation)"
        earlier = []
        for unit in units:
            if not unit["text"] or not unit["text"].strip():
                raise ValueError(f"Empty target text at {unit['source']}")
            yield unit, {"history_start": prefix, "previous_messages": previous,
                         "earlier_sentences_in_target_message": list(earlier)}
            earlier.append(unit["text"])
        history[role] = (completed, role, " ".join(earlier))
        completed += 1


def _balanced_draw(by_dialogue: dict[str, list[dict]], seed: int, role: str, label: str, cap: int) -> list[dict]:
    """Sample without replacement, one sentence per dialogue per round within a stratum."""
    rng = random.Random(sha256_json([seed, "persuasion", role, label]))
    queues = {dialogue: list(by_dialogue[dialogue]) for dialogue in sorted(by_dialogue)}
    for queue in queues.values():
        rng.shuffle(queue)
    selected = []
    while queues and len(selected) < cap:
        active = list(queues)
        rng.shuffle(active)
        for dialogue in active[:cap - len(selected)]:
            selected.append(queues[dialogue].pop())
            if not queues[dialogue]:
                del queues[dialogue]
    return selected


def _example_dialogue_hashes(root: Path) -> tuple[str, ...]:
    """Read the audited exclusions from a private input, never from tracked code."""
    path = root / _EXAMPLE_DIALOGUE_FILE
    if not path.is_file():
        path = DATA_DIR / "preregistration" / "private" / _EXAMPLE_DIALOGUE_FILE
    if not path.is_file():
        raise FileNotFoundError(f"Original or legacy Persuasion input requires {path}")
    entries = tuple(path.read_text(encoding="utf-8").split())
    if len(set(entries)) != _EXAMPLE_DIALOGUE_COUNT or len(entries) != _EXAMPLE_DIALOGUE_COUNT or any(
        not re.fullmatch(r"[0-9a-f]{64}", token) for token in entries
    ):
        raise ValueError("Expected seven unique SHA-256 dialogue exclusions")
    return entries


def _references(labels: list[str], asked: dict[str, str]) -> dict[str, str]:
    """Human codes of one sentence for the asked codes of its role, keyed by question id.

    Yes for each asked code among its labels and No for the others. A sentence whose only label is the rest
    category "other" gives no basis for any asked code, so its human code is an abstention for every code.
    """
    if not set(labels) & asked.keys():
        return {qid: HUMAN_ABSTENTION for qid in asked.values()}
    return {qid: "Yes" if label in labels else "No" for label, qid in asked.items()}


def select_inputs(root: Path, seed: int, *, stratum_cap: int = STRATUM_CAP) -> tuple[list[dict], list[dict], dict]:
    """Read the native workbook; stratify by primary and use both annotation slots as reference."""
    if type(stratum_cap) is not int or stratum_cap < 1:
        raise ValueError("The number of sentences per primary label and speaker role must be a positive integer")
    _, header = next(iter_xlsx_rows(root / native._FILE, native._SHEET, columns="A"))
    fictional = header.get("A") == _FIXTURE_MARKER
    exclusion_hashes = None if fictional else _example_dialogue_hashes(root)
    questions = _questions(fictional)
    by_role = {role: {q["label"]: q["id"] for q in questions if q["role"] == role} for role in ROLES}
    strata = defaultdict(lambda: defaultdict(list))
    excluded = {}
    source_sentences = source_dialogues = 0
    for group in native.iter_groups(root):
        dialogue = group["id"]
        source_dialogues += 1
        source_sentences += len(group["units"])
        excluded_id = None
        if fictional and dialogue in _FICTIONAL_EXCLUSIONS:
            excluded_id = dialogue
        elif not fictional or not dialogue.startswith("fictional-"):
            # Dialogues without a fictional- identifier are matched against the private exclusion list.
            if exclusion_hashes is None:
                exclusion_hashes = _example_dialogue_hashes(root)
            digest = sha256(dialogue.encode("utf-8")).hexdigest()
            if digest in exclusion_hashes:
                excluded_id = _FICTIONAL_EXCLUSIONS[exclusion_hashes.index(digest)] if fictional else dialogue
        if excluded_id is not None:
            excluded[excluded_id] = len(group["units"])
            continue
        for unit, context in _units_with_context(group):
            role = unit["details"]["role"]
            labels = unit["annotations"][0]["values"]
            if not labels or set(labels).difference(by_role[role], {"other"}):
                raise ValueError(f"Missing or unrecognised {role} annotation at {unit['source']}")
            target = {
                "dataset": "persuasion", "cluster_id": dialogue, "target_id": f"{dialogue}/{unit['id']}",
                "text": unit["text"], "role": role, "context": context,
                "references": _references(labels, by_role[role]),
            }
            strata[role, labels[0]][dialogue].append(target)
    selected = []
    eligible_counts, selected_counts = {}, {}
    for role in ROLES:
        eligible_counts[role], selected_counts[role] = {}, {}
        for label in [*by_role[role], "other"]:
            by_dialogue = strata[role, label]
            draw = _balanced_draw(by_dialogue, seed, role, label, stratum_cap)
            eligible_counts[role][label] = sum(map(len, by_dialogue.values()))
            selected_counts[role][label] = len(draw)
            selected.extend(draw)
    audit = {
        "seed": seed, "per_primary_label_cap": stratum_cap, "source_dialogues": source_dialogues,
        "source_sentences": source_sentences, "eligible_dialogues": source_dialogues - len(excluded),
        "excluded_example_dialogues": excluded, "excluded_example_sentences": sum(excluded.values()),
        "eligible_by_role_and_primary": eligible_counts, "selected_by_role_and_primary": selected_counts,
        "selected_by_role": dict(Counter(t["role"] for t in selected)), "selected_targets": len(selected),
        "selected_dialogues": len({t["cluster_id"] for t in selected}),
        "added_definitions": {q["id"]: q["definition"] for q in questions
                                 if isinstance(q["definition_source"], str)},
        "example_origin": "invented rehearsal examples" if fictional else "first original codebook example",
        "embedded_illustrations_removed": {q["id"]: q["omitted_illustrations"] for q in questions
                                           if q["omitted_illustrations"]},
        "context_order": "Workbook row order; adjacent rows sharing role and turn form one message.",
    }
    return selected, questions, audit
