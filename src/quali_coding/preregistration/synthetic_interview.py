"""Compose invented German interview excerpts and their paired rehearsal ratings."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
import random
import re

from quali_coding.paths import ROOT
from .synthetic_interview_evidence import evidence_passages
from .synthetic_interview_scenes import scene_turns


_WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
_TIME_MARK = re.compile(r"#\d{2}:\d{2}:\d{2}\.\d#")
_SPEAKER = re.compile(r"^(?:I|B):\s*", re.MULTILINE)
_COURSES = (
    ("Stadtgeschichten", "Alltagsbeobachtung"),
    ("Schreiben in Gruppen", "Bilder lesen"),
    ("Gespräche führen", "Lernen mit Medien"),
    ("Lebensgeschichten", "Werkstatt Stadtteil"),
    ("Sprache im Alltag", "Orte und Wege"),
    ("Lernen vor Ort", "Texte im Gespräch"),
    ("Dinge erzählen", "Werkstatt Vermittlung"),
    ("Menschen im Quartier", "Perspektiven auf Schule"),
)

# The two course recollections refer to the same teaching period. The early,
# middle and late recollections refer to different times across the semester.
_PHASES = {
    "early": ("Wenn Sie an die ersten Wochen denken, was fällt Ihnen da ein?",
              "Gehen wir mal an den Semesteranfang. Wie war das damals für Sie?"),
    "course_a": ("Bleiben wir bei einer gewöhnlichen Kurswoche. Wie war es bei „{a}“?",
                 "Schauen wir auf die Veranstaltungen. Wie haben Sie „{a}“ erlebt?"),
    "level_detail": ("Fällt Ihnen ein konkretes Beispiel aus dem Semester ein?",
                     "Erzählen Sie einmal von einem Tag, an den Sie sich besonders gut erinnern."),
    "middle": ("Was ist Ihnen von der Zeit um die Semestermitte in Erinnerung geblieben?",
               "Springen wir mal in die Mitte des Semesters. Was war da bei Ihnen los?"),
    "course_b": ("Und wenn Sie an dieselben Wochen in „{b}“ denken?",
                 "Wie war das zur selben Zeit drüben bei „{b}“?"),
    "late": ("Wie sahen dann die letzten Wochen für Sie aus?",
             "Nehmen wir die Zeit kurz vor Semesterende. Woran erinnern Sie sich?"),
    "level": ("Wenn Sie auf das ganze Semester zurückblicken, wie würden Sie das für sich beschreiben?",
              "Was würden Sie über das Semester als Ganzes sagen, mit ein bisschen Abstand?"),
}
# Keep neighbouring cues in the same part of student life. The interviewer
# can ask about a subject without naming a scale point, direction or contrast.
_CONVERSATION = {
    "kompetenz": ("Übungen", "Wie kamen Sie mit den Aufgaben zurecht?", "Wie ging es Ihnen beim Ausprobieren eines Lösungswegs?"),
    "pruefungserwartung": ("Übungen", "Und was ging Ihnen mit Blick auf die Prüfung durch den Kopf?", "Was dachten Sie dabei über die Klausur?"),
    "begeisterung": ("Erleben", "Was passierte bei Ihnen, wenn etwas Neues vorgestellt wurde?", "Was haben Sie aus der Stunde mit nach Hause genommen?"),
    "freude_interesse": ("Erleben", "Wie war es für Sie, sich mit dem Stoff zu beschäftigen?", "Was ging Ihnen beim Lesen oder Zuhören durch den Kopf?"),
    "langeweile": ("Erleben", "Wie haben Sie die Zeit in den Sitzungen erlebt?", "Wie fühlte sich so eine Stunde für Sie an?"),
    "frustration": ("Erleben", "Wie war das für Sie, wenn etwas nicht gleich klappte?", "Wie ging es Ihnen, wenn Sie an einer Stelle festhingen?"),
    "wichtigkeit": ("Bedeutung", "Was lag Ihnen persönlich an dem Thema?", "Welche Rolle spielte das Thema für Sie selbst?"),
    "nuetzlichkeit": ("Bedeutung", "Haben Sie dabei an Ihren späteren Beruf gedacht?", "Wie haben Sie das mit Ihrer künftigen Arbeit verbunden?"),
    "opportunitaetskosten": ("Arbeit", "Wie passte das zu Ihren anderen Plänen?", "Was war in der Woche sonst bei Ihnen los?"),
    "benoetigte_anstrengung": ("Arbeit", "Was verlangten Ihnen die Aufgaben ab?", "Was war nötig, um da mitzukommen?"),
    "tatsaechliche_anstrengung": ("Arbeit", "Wie sah es mit dem aus, was Sie dann selbst getan haben?", "Was haben Sie tatsächlich in die Vorbereitung gesteckt?"),
}
_CLOSINGS = (
    "", "Danke.", "Danke schön.", "Vielen Dank dafür.", "Vielen Dank fürs Erzählen.",
    "Danke für Ihre Zeit heute.", "Dann vielen Dank für Ihre Zeit.",
    "Ich danke Ihnen für das Gespräch heute.", "Danke, dass Sie davon erzählt haben.",
    "Gut, dann sind wir für heute am Ende angekommen.",
    "Danke, dass Sie heute so viel Zeit mitgebracht haben.",
    "Dann machen wir für heute Schluss. Danke Ihnen für das Gespräch.",
    "Danke für Ihre Zeit. Wir können das Gespräch an dieser Stelle beenden.",
)


def word_count(text: str) -> int:
    return len(_WORD.findall(_TIME_MARK.sub("", _SPEAKER.sub("", text))))


def interview_lengths(plan: Path | None = None) -> tuple[int, ...]:
    """Read the same ordered fictional roster that the R target supplies."""
    with (plan or ROOT / "R/synthetic_interview_lengths.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if [row["subset"] for row in rows] != ["main"] * 24 + ["training"] * 10:
        raise ValueError("Expected 24 fictional main interviews followed by ten fictional training interviews")
    return tuple(int(row["spoken_words"]) for row in rows)


@dataclass
class _Topic:
    name: str
    ratings: dict[str, str]
    clues: dict[str, str]


def _topic(number, index, item, aspects, courses, rng):
    ratings = {a["id"]: a["allowed_values"][(number + index + j) % len(a["allowed_values"])]
               for j, a in enumerate(aspects)}
    # Closely related accounts share a tendency, while adjacent differences
    # allow a student to enjoy an activity without getting carried away by it.
    if item["id"] in {"begeisterung", "freude_interesse", "langeweile"} and ratings["durchschnitt"] != "keine Angabe":
        ordered = ("1", "1-2", "2", "2-3", "3", "3-4", "4", "4-5", "5")
        step = (4 * number + 1) % len(ordered)
        if item["id"] == "langeweile":
            step = len(ordered) - 1 - step
        if item["id"] == "freude_interesse":
            step = min(len(ordered) - 1, step + number % 2)
        ratings["durchschnitt"] = ordered[step]
    # If nearly every experience is at one endpoint, a large directional
    # change or a large contrast between courses would contradict that account.
    if ratings["durchschnitt"] in {"1", "5"}:
        ratings["trend"] = "Constant" if ratings["trend"] != "Missing" else "Missing"
        if ratings["kontextabhaengigkeit"] == "Ja":
            ratings["kontextabhaengigkeit"] = "Nein"
    clues = evidence_passages(item["id"], ratings["durchschnitt"], ratings["trend"],
                              ratings["kontextabhaengigkeit"], rng, courses=courses)
    return _Topic(item["id"], ratings, clues)


def _dialogue(topics, courses, seed):
    rng = random.Random(seed)
    turns = []
    for phase, questions in _PHASES.items():
        by_subject = {}
        for t in topics:
            if t.clues[phase]:
                by_subject.setdefault(_CONVERSATION[t.name][0], []).append(t)
        groups = list(by_subject.values())
        rng.shuffle(groups)
        first = True
        for group in groups:
            rng.shuffle(group)
            for start in range(0, len(group), 2):
                pair = group[start:start + 2]
                if first:
                    prompt = rng.choice(questions).format(a=courses[0], b=courses[1])
                    first = False
                else:
                    prompt = rng.choice(_CONVERSATION[pair[0].name][1:])
                turns.append((prompt, " ".join(t.clues[phase] for t in pair)))
    return turns


def _interleave(turns, scenes):
    # Keep the order of the participant's recollections. Place the campus
    # anecdotes between them, so the transcript opens and closes with evidence.
    result = list(turns[:1])
    gaps = len(turns) - 1
    for i, turn in enumerate(turns[1:]):
        result.extend(scenes[i * len(scenes) // gaps:(i + 1) * len(scenes) // gaps])
        result.append(turn)
    return result


def _scene_selection(scenes, remaining, rng):
    # Fill the space using complete exchanges. A natural final courtesy is
    # optional. No sentence is truncated or repeated to reach a word target.
    # In a shorter exchange the participant gives the incident and omits its
    # later elaboration. Choose once per scene, before selecting whole turns.
    varied = []
    for question, answer in scenes:
        sentences = re.split(r"(?<=[.!?]) +", answer)
        stop = rng.choice((1, 2, len(sentences), len(sentences)))
        varied.append((question, " ".join(sentences[:stop])))
    paths = {0: None}
    for i, (question, answer) in enumerate(varied):
        size = word_count(question) + word_count(answer)
        for used in tuple(paths):
            new = used + size
            if new <= remaining and new not in paths:
                paths[new] = (used, i)
        if remaining in paths:
            break
    endings = list(_CLOSINGS)
    rng.shuffle(endings)
    for ending in endings:
        used = remaining - word_count(ending)
        if used in paths:
            selected = []
            while used:
                used, i = paths[used]
                selected.append(varied[i])
            return selected[::-1], ending
    raise ValueError(f"No whole exchanges fit the remaining {remaining} words")


def _transcribe(exchanges, closing, rng):
    # Invented elapsed times give the native prompt realistic transcription
    # overhead without adding spoken words or supplying any rating information.
    # Emit time marks at turn boundaries, as if navigating a fictional recording.
    lines = []
    elapsed = 0.0
    last_mark = 0.0
    for question, answer in exchanges:
        for speaker, utterance in (("I", question), ("B", answer)):
            elapsed += word_count(utterance) * 60 / rng.randint(116, 153) + rng.uniform(0.2, 1.3)
            if elapsed - last_mark >= 10:
                whole_seconds, tenths = divmod(round(elapsed * 10), 10)
                minutes, seconds = divmod(whole_seconds, 60)
                hours, minutes = divmod(minutes, 60)
                utterance += f" #{hours:02d}:{minutes:02d}:{seconds:02d}.{tenths}#"
                last_mark = elapsed
            lines.append(f"{speaker}: {utterance}")
    if closing:
        lines.append("I: " + closing)
    return "\n".join(lines)


def make_interview(number, length, contract):
    """Return the transcript and the primary synthetic reference values it supports."""
    rng = random.Random(38091 + number)
    courses = rng.choice(_COURSES)
    order = list(enumerate(contract["items"]))
    rng.shuffle(order)
    topics = []
    turns = []
    for i, item in order:
        topic = _topic(number, i, item, contract["aspects"], courses, rng)
        if not any(topic.clues.values()):
            continue
        candidate = _dialogue([*topics, topic], courses, number)
        size = sum(word_count(q) + word_count(a) for q, a in candidate)
        if size <= length * 0.80:
            topics.append(topic)
            turns = candidate
    if len(turns) < 2:
        raise ValueError("Interview needs evidence in separate turns")
    remaining = length - sum(word_count(q) + word_count(a) for q, a in turns)
    scenes, closing = _scene_selection(scene_turns(rng, courses), remaining, rng)
    exchanges = _interleave(turns, scenes)
    return _transcribe(exchanges, closing, rng), {t.name: t.ratings for t in topics}
