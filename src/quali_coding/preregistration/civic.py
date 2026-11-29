"""Read the native Civic consensus workbook, remove example reports, and select neighboring days."""
from __future__ import annotations

import csv
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from quali_coding.dataset_adapters._xlsx import iter_xlsx_rows
from .collection_policy import setting
from .civic_eligibility import MINIMUM_YES_REPORTS, low_support_codes
from quali_coding.paths import CODEBOOK_DIR, DATA_DIR

CODEBOOK = CODEBOOK_DIR / "study" / "civic-identity.json"
EXAMPLE_SOURCE_FILE = DATA_DIR / "preregistration" / "private" / "civic-example-reports.csv"
WORKBOOK = Path("gold/Konsens.xlsx")
SINGLE_CODER_WORKBOOK = Path("gold/Reliability.xlsx")  # read through dataset_adapters/civic.py
LOCAL_EXCLUSIONS = "example-sources.csv"
LOCAL_EXAMPLES = "prompt-examples.json"
OMITTED = {"other_activity", "other_topic"}
EPOCH = date(1899, 12, 30)
CONTEXT_RULE = "Code only the target report. Use neighboring reports only to clarify unclear wording in the target."
# The two single coders of the reliability workbook, named after the codebook's numbering
# (dataset_codes "rater_1" and "rater_2"); the value is the column prefix in gold/Reliability.xlsx.
SINGLE_CODERS = {"rater_1": "i", "rater_2": "e"}
# A single coder sometimes coded one report in several numbered parts.
SINGLE_CODER_RULE = ("A code is Yes for a report if the single coder gave it to any part of the report, "
                     "otherwise No.")


def _questions(root: Path) -> tuple[list[dict], dict[str, str], list[str]]:
    overrides = root / LOCAL_EXAMPLES
    supplied = json.loads(overrides.read_text(encoding="utf-8")) if overrides.is_file() else None
    if supplied == _INVENTED_EXAMPLES:
        guide = json.loads((CODEBOOK_DIR / "rehearsal/civic-identity.json").read_text(encoding="utf-8"))
        for question in guide["questions"]:
            rules = question.pop("rules", None)
            question.update(example=supplied[question["id"]], example_source=LOCAL_EXAMPLES)
            if rules:
                question["rules"] = rules
        return guide["questions"], guide["columns"], guide["task_rules"]
    task = json.loads(CODEBOOK.read_text(encoding="utf-8"))["tasks"][0]
    # Keep the coding criteria (including the certain/uncertain future distinction)
    # while removing the manual's two accompanying illustrative diary sentences.
    task_rules = [re.sub(r" \(e\.g\., “[^”]*”\)", "", r["text"]) for r in task["rules"]]
    questions, columns = [], {}
    for option in task["options"]:
        code = option["code"]
        columns[code] = option["dataset_codes"]["consensus"]
        if code in OMITTED:
            continue
        definition = option["definition"]
        rules = list(option.get("rules", []))
        kind = "typical"
        if code == "no_civic_moment" and definition is None:
            rule = rules.pop(0)
            # The supplementary method explains the criterion outside Table S3. Its
            # parenthetical diary illustration belongs only in the examples-on condition.
            criterion, separator, _ = rule["text"].partition(" (e.g.,")
            if not separator:
                raise ValueError("Cannot separate the 'not felt' criterion from its illustrative example.")
            definition = {"text": criterion.rstrip(".") + ".", "source": rule["source"]}
            kind = "illustrative"
        if not definition or not definition.get("text"):
            raise ValueError(f"Missing Civic definition: {code}")
        example = next(e for e in option["examples"] if e["kind"] == kind)
        # References to another column of the printed manual aren't meaningful in
        # a prompt; substantive examples of what a definition includes stay fixed.
        wording = re.sub(r"\s*\(see (?:atypical )?example (?:on the )?right\)", "",
                         definition["text"], flags=re.IGNORECASE)
        question = {
            "id": code, "label": option["label"], "definition": wording,
            "definition_source": definition["source"]["locator"],
            "example": supplied[code] if supplied is not None else example["input"],
            "example_source": LOCAL_EXAMPLES if supplied is not None else example["source"]["locator"],
        }
        if rules:
            question["rules"] = [r["text"] for r in rules]
        questions.append(question)
    return questions, columns, task_rules


def _exclusions(path: Path) -> set[tuple[str, date]]:
    """Person and ISO date of each sure or likely example report in the CSV table."""
    with path.open(encoding="utf-8", newline="") as source:
        keys = {(row["person"], date.fromisoformat(row["date"]))
                for row in csv.DictReader(source) if row["match"] in {"sure", "likely"}}
    if not keys:
        raise ValueError(f"No confirmed or likely Civic example reports in {path.name}.")
    return keys


def _prompt_date(raw: str) -> date:
    if raw.isdigit():
        return EPOCH + timedelta(days=int(raw))
    return date.fromisoformat(raw)


def select_inputs(
    root: Path, seed: int, *, minimum_yes_reports: int = MINIMUM_YES_REPORTS, context_policy: str | None = None,
) -> tuple[list[dict], list[dict], dict]:
    """Keep all eligible reports. The seed is used downstream for question order."""
    if context_policy is None:
        context_policy = setting("Civic-Context")
    rules = {
        "adjacent-reports": "Use the immediately preceding and following eligible reports from the same participant, ordered by date and then by workbook row within each date.",
        "distinct-dates": "Use the last eligible report on the nearest earlier date and the first on the nearest later date for the same participant.",
    }
    if context_policy not in rules:
        raise ValueError(f"Unknown Civic context policy: {context_policy}")
    questions, source_names, task_rules = _questions(root)
    source_file = root / LOCAL_EXCLUSIONS
    excluded = _exclusions(source_file if source_file.is_file() else EXAMPLE_SOURCE_FILE)
    rows = iter_xlsx_rows(root / WORKBOOK, "Tabelle3")
    _, header = next(rows)
    by_name = {name: col for col, name in header.items()}
    required = {"ID", "dciv", "promptDate", *source_names.values()}
    if required - by_name.keys() or any(list(header.values()).count(name) != 1 for name in required):
        raise ValueError("Missing or duplicate consensus workbook headings.")
    question_columns = {q["id"]: by_name[source_names[q["id"]]] for q in questions}

    by_person = defaultdict(list)
    source_people, matched = set(), Counter()
    invalid, positive = Counter(), Counter()
    n_rows = blank_texts = 0
    for row_number, row in rows:
        person = row.get(by_name["ID"], "")
        if not person:
            continue
        n_rows += 1
        source_people.add(person)
        day = _prompt_date(row[by_name["promptDate"]])
        if (person, day) in excluded:
            matched[person, day] += 1
            continue
        text = row.get(by_name["dciv"], "")
        if text.strip() in {"", "."}:
            blank_texts += 1
            continue
        references = {}
        for code, col in question_columns.items():
            reference = {"1": "Yes", "0": "No"}.get(row.get(col))
            references[code] = reference
            if reference is None:
                invalid[code] += 1
            elif reference == "Yes":
                positive[code] += 1
        target = {"dataset": "civic", "cluster_id": person, "target_id": f"report:{row_number}",
                  "text": text, "references": references, "task_rules": task_rules}
        by_person[person].append((day, row_number, target))
    if set(matched) != excluded or any(n != 1 for n in matched.values()):
        raise ValueError("Every audited Civic example must identify exactly one workbook report.")

    counts = {q["id"]: positive[q["id"]] for q in questions}
    excluded_low_support = low_support_codes(counts, minimum_yes_reports)
    questions = [q for q in questions if q["id"] not in excluded_low_support]
    if not questions:
        raise ValueError("No Civic codes meet the minimum number of eligible positive reports")

    targets, tied_days = [], 0
    for entries in by_person.values():
        entries.sort(key=lambda e: (e[0], e[1]))
        days = [entry[0] for entry in entries]
        tied_days += sum(n > 1 for n in Counter(days).values())
        for index, (day, _, target) in enumerate(entries):
            before, after = index - 1, index + 1
            if context_policy == "distinct-dates":
                before, after = bisect_left(days, day) - 1, bisect_right(days, day)
            target["context"] = {
                "previous_report": entries[before][2]["text"] if before >= 0 else None,
                "next_report": entries[after][2]["text"] if after < len(entries) else None,
            }
            target["references"] = {q["id"]: target["references"][q["id"]] for q in questions}
            targets.append(target)
    single_coders = _single_coder_references(root, targets, questions)
    return targets, questions, {
        "source_reports": n_rows, "source_people": len(source_people), "excluded_example_reports": len(matched),
        "excluded_blank_reports": blank_texts, "selected_targets": len(targets), "selected_people": len(by_person),
        "invalid_reference_counts": dict(invalid), "positive_counts": counts,
        "minimum_yes_reports": minimum_yes_reports, "excluded_low_support": excluded_low_support,
        "eligible_person_days_with_ties": tied_days, "context_rule": CONTEXT_RULE,
        "general_coding_rules": len(task_rules),
        "neighbor_tie_rule": rules[context_policy],
        "daily_question_status": "The original participant question is excluded from the study prompts.",
        "single_coders": single_coders, "single_coder_rule": SINGLE_CODER_RULE,
    }


def _single_coder_references(root: Path, targets: list[dict], questions: list[dict]) -> dict:
    """Add each single coder's report-level codes to the selected reports that coder coded, as further
    reference data; the prompts do not use them. Return the counts for the selection audit.

    Rows marked "no answer", rows without readable codes, and rows that link to no selected report or to
    more than one report are left out and counted.
    """
    from quali_coding.dataset_adapters import civic as adapter

    options = _single_coder_columns(root)
    sheet_codes = adapter.load_questions(root)
    selected = {t["target_id"]: t for t in targets}
    columns, parts = {}, {name: defaultdict(list) for name in SINGLE_CODERS}
    left_out = {name: Counter() for name in SINGLE_CODERS}
    source_rows = Counter()
    for name, prefix in SINGLE_CODERS.items():
        columns[name] = {q["id"]: options[name][q["id"]] for q in questions}
        known = set(sheet_codes[f"individual_content_{prefix}"]["options"])
        if not set(columns[name].values()) <= known:
            raise ValueError(f"The reliability workbook lacks code columns of single coder {name}.")
    coder = {prefix: name for name, prefix in SINGLE_CODERS.items()}
    for group in adapter.iter_groups(root):
        for unit in group["units"]:
            for annotation in unit["annotations"]:
                if annotation["reference"] != "individual":
                    continue
                name = coder[annotation["rater_id"]]
                source_rows[name] += 1
                if unit["kind"] != "daily_narrative":
                    left_out[name]["several_report_links" if unit["details"]["consensus_link"] == "ambiguous"
                                   else "no_report_link"] += 1
                elif unit["id"] not in selected:
                    left_out[name]["report_not_selected"] += 1
                elif annotation["details"]["no_answer_indicator_as_stored"] == "1":
                    left_out[name]["no_answer"] += 1
                elif annotation["values"] is None:
                    left_out[name]["no_readable_codes"] += 1
                else:
                    parts[name][unit["id"]].append(set(annotation["values"]))
    audit = {}
    for name, prefix in SINGLE_CODERS.items():
        for target_id, coded in parts[name].items():
            references = {code: "Yes" if any(column in part for part in coded) else "No"
                          for code, column in columns[name].items()}
            selected[target_id].setdefault("references_single", {})[name] = references
        coded_reports = [selected[t]["references_single"][name] for t in parts[name]]
        audit[name] = {
            "source_column_prefix": prefix, "source_rows": source_rows[name],
            "reports": len(parts[name]),
            "reports_in_parts": sum(len(p) > 1 for p in parts[name].values()),
            "reports_in_parts_with_different_codes": sum(
                len({frozenset(part) for part in p}) > 1 for p in parts[name].values()),
            "rows_left_out": dict(sorted(left_out[name].items())),
            "codes_without_yes": [q["id"] for q in questions
                                  if not any(r[q["id"]] == "Yes" for r in coded_reports)],
            "codes_without_no": [q["id"] for q in questions
                                 if not any(r[q["id"]] == "No" for r in coded_reports)],
        }
    return audit


def _single_coder_columns(root: Path) -> dict[str, dict[str, str]]:
    """Per single coder, the reliability workbook column of every code: from the study codebook, or for the
    invented rehearsal data an invented column name, so that the rehearsal never opens the study codebook."""
    overrides = root / LOCAL_EXAMPLES
    if overrides.is_file() and json.loads(overrides.read_text(encoding="utf-8")) == _INVENTED_EXAMPLES:
        consensus = json.loads((CODEBOOK_DIR / "rehearsal/civic-identity.json").read_text(encoding="utf-8"))["columns"]
        return {name: {code: prefix + column for code, column in consensus.items()}
                for name, prefix in SINGLE_CODERS.items()}
    options = json.loads(CODEBOOK.read_text(encoding="utf-8"))["tasks"][0]["options"]
    return {name: {o["code"]: o["dataset_codes"][name] for o in options} for name in SINGLE_CODERS}


# Fabricated examples for a shareable rehearsal. The real study uses the checked
# original examples selected above. No diary reports are copied into this fixture.
_INVENTED_EXAMPLES = {
    "leisure": "Im Café am Park verbrachte ich den freien Nachmittag.",
    "school": "Im Klassenzimmer legten wir neues Papier bereit.",
    "university": "Vorlesungsbeginn war heute ausnahmsweise früher.",
    "media": "Auf dem Nachrichtenportal las ich die Meldung.",
    "work": "An meinem Arbeitsplatz organisierten wir die Ablage.",
    "friends": "Eine gute Freundin begleitete mich zur Sitzung.",
    "partner": "Mein Partner kam mit auf den Abendspaziergang.",
    "family": "Mein Vater half beim Aufbau der Stellwände.",
    "housemates": "Die Mitbewohnerin aus meiner WG war dabei.",
    "colleagues": "Zwei Kolleginnen aus der Werkstatt kamen dazu.",
    "teachers": "Unsere Lehrerin erklärte die neuen Öffnungszeiten.",
    "clients": "Ich half einem Patienten bei der Anmeldung.",
    "acquaintances": "Ein Bekannter vom Markt war auch dort.",
    "environmental_stimulus": "Auf der Bank lag ein Flyer für die Versammlung.",
    "formal_participation": "Ich gab im Wahllokal meine Stimme ab.",
    "activism": "Wir demonstrierten für den barrierefreien Umbau.",
    "civic_engagement": "Ich reparierte ehrenamtlich Bücher für die Nachbarschaftsbücherei.",
    "studying": "Heute wiederholte ich die Aufgaben für das Seminar.",
    "teaching": "Ich brachte einer Anfängergruppe das Kartenspiel bei.",
    "sports": "Wir spielten eine Stunde Badminton.",
    "shopping": "Ich kaufte neue Stifte im Schreibwarenladen.",
    "passive_information_seeking": "Die Nachricht hörte ich zufällig im Radio.",
    "conversation": "Wir sprachen über die Eröffnung des Jugendhauses.",
    "active_information_seeking": "Ich recherchierte gezielt die Ratsbeschlüsse.",
    "reflection": "Auf dem Heimweg dachte ich lange über die Sitzung nach.",
    "positive": "Das gemeinsame Pflanzen hat mich sehr gefreut.",
    "negative": "Die abgesagte Veranstaltung hat mich frustriert.",
    "political": "Wir besprachen die Abstimmung im Landtag.",
    "societal": "Wir tauschten uns über bezahlbare Wohnungen aus.",
    "belonging": "Bei der Aktion fühlte ich mich als aktives Mitglied der Gesellschaft.",
    "connectedness": "Ich fühlte mich unserer Gruppe eng verbunden.",
    "internal": "Weil mir Leseförderung wichtig ist, half ich gern.",
    "external": "Ich hatte zugesagt und empfand es als meine Pflicht.",
    "private_reasons": "Wegen eines privaten Termins blieb ich der Aktion fern.",
    "chosen_break": "Ich nahm mir bewusst eine Woche Abstand von der Initiative.",
    "no_civic_moment": "Heute hatte ich überhaupt nicht das Gefühl, Teil des gesellschaftlichen Lebens zu sein.",
}


def generate_source(root: Path) -> None:
    """Write an invented native consensus workbook plus its two source-material sidecars."""
    from .synthetic_xlsx import write_xlsx

    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"Synthetic fixture needs an empty dataset directory: {root}")
    (root / "gold").mkdir(parents=True)
    (root / LOCAL_EXAMPLES).write_text(json.dumps(_INVENTED_EXAMPLES, ensure_ascii=False), encoding="utf-8")
    (root / LOCAL_EXCLUSIONS).write_text(
        "code,person,date,match\nconversation,fictional-A,2030-01-02,sure\n",
        encoding="utf-8",
    )
    _, codes, _ = _questions(root)
    columns = ["ID", "dciv", "civaud", "dcivcom", "dcivexpl", "dcivrec", "dnews2",
               "newsaud", "dnews1", "promptDate", "promptTime", "recDate", "recTime", "follow-up"]
    rows = [[*columns, *codes.values()]]
    reports = [
        ("A", 1, "Beim Frühstück las ich den Aushang im Schaukasten.", ["environmental_stimulus"]),
        ("A", 2, "Nur für das fiktive Beispiel reserviert.", ["conversation"]),
        ("A", 3, ".", []),
        ("A", 4, "Das Treffen war in der Aula. Ich half beim Sortieren der Bücher.", ["school", "civic_engagement"]),
        ("A", 4, "Später übten wir zu zweit für das Seminar.", ["studying"]),
        ("A", 5, "Die Bücher sollten ins Jugendhaus. Darüber sprachen wir noch.", ["conversation"]),
        ("B", 1, "In der Berufsschule gab es eine offene Sprechstunde.", ["school"]),
        ("B", 2, "Heute nahm ich absichtlich Abstand vom Stadtteilrat.", ["chosen_break"]),
        ("B", 4, "Ich kümmerte mich um meine Familie und erledigte Einkäufe.", ["family", "shopping"]),
        ("C", 3, "Mein Mitbewohner las mir die Nachricht vor.", ["housemates", "passive_information_seeking"]),
        ("C", 6, "Ich bin zur Wahl gegangen, weil ich eine Zusage einhalten wollte.", ["formal_participation", "external"]),
        ("D", 2, " ", []),
    ]
    # Cover each code in several independent fictional participants. These
    # invented reference profiles exercise the per-label denominators in R.
    scenes = [
        ("Im Museum traf ich eine Freundin und einen Bekannten. Wir unterhielten uns über Pflege im Alter.",
         ["leisure", "friends", "acquaintances", "conversation", "societal"]),
        ("In der Schule zeigte ich Schülerinnen gemeinsam mit ihrem Lehrer, wie man den Atlas liest.",
         ["school", "clients", "teaching", "teachers"]),
        ("Für das Seminar an der Universität habe ich mit zwei Mitstudierenden die Quellen geübt.",
         ["university", "studying", "colleagues"]),
        ("In der Werkstatt erzählte mir mein Partner von der Radiosendung, die dort zufällig lief.",
         ["work", "partner", "media", "passive_information_seeking"]),
        ("Mein Bruder und meine Mitbewohnerin besorgten mit mir Stoff für den Stand.",
         ["family", "housemates", "shopping"]),
        ("Das Plakat am Rathaus erinnerte mich an die Wahl. Aus Pflichtgefühl habe ich gewählt.",
         ["environmental_stimulus", "formal_participation", "political", "external"]),
        ("Wir demonstrierten für eine sichere Querung. Das Thema liegt mir am Herzen; die Begeisterung war groß.",
         ["activism", "internal", "positive"]),
        ("Ich half ehrenamtlich beim Vereinsturnier und spielte mit. Ich fühlte mich unserer Gruppe eng verbunden.",
         ["civic_engagement", "sports", "connectedness"]),
        ("Ich suchte gezielt nach dem Ratsbeschluss und dachte darüber nach. Die Entscheidung machte mich traurig.",
         ["active_information_seeking", "reflection", "negative"]),
        ("Beim Vorlesetag fühlte ich mich als aktives Mitglied der Gesellschaft.", ["belonging"]),
        ("Ich nehme mir bewusst Abstand von öffentlichen Terminen, weil ich private Angelegenheiten regeln muss.",
         ["chosen_break", "private_reasons"]),
        ("Heute habe ich mich überhaupt nicht als Teil des gesellschaftlichen Lebens gefühlt.", ["no_civic_moment"]),
    ]
    # The last nine invented diaries provide extra observations for common codes.
    # The fixture deliberately leaves five candidates below the eligibility threshold.
    common_scenes = {
        "teachers": ("In der Schule brachte ich den Jugendlichen meiner Beratungsgruppe bei, einen Atlas zu lesen.",
                     ["school", "clients", "teaching"]),
        "housemates": ("Mein Bruder und ich kauften Stoff für den Stand ein.", ["family", "shopping"]),
        "formal_participation": ("Das Plakat am Rathaus machte mich auf die Debatte im Stadtrat aufmerksam.",
                                 ["environmental_stimulus", "political"]),
        "chosen_break": ("Wegen eines privaten Termins verpasste ich das heutige Treffen.", ["private_reasons"]),
    }
    for index, person in enumerate("EFGHIJKLMNOPQRS"):
        for day, (text, positives) in enumerate(scenes, 1):
            if index >= 6:
                for code in positives:
                    if code in common_scenes:
                        text, positives = common_scenes[code]
                        break
            reports.append((person, day, f"Tagesnotiz {person}: {text}", positives))
    for person, day, text, positive in reports:
        serial = (date(2030, 1, day) - EPOCH).days
        indicators = [int(code in positive) for code in codes]
        if person == "A" and day == 5:
            indicators[list(codes).index("conversation")] = 2
        rows.append([f"fictional-{person}", text, *([None]*7), serial, "12:00", serial, "12:05", 0, *indicators])
    write_xlsx(root / WORKBOOK, {"Tabelle3": rows})
    write_xlsx(root / SINGLE_CODER_WORKBOOK, {"Tabelle1": _invented_reliability_rows(root, reports)})


def _invented_reliability_rows(root: Path, reports: list[tuple[str, int, str, list[str]]]) -> list[list]:
    """Invented single-coder rows in the reliability workbook's column layout, for some invented reports.

    Rater 1 codes participants E to H and rater 2 participants F to I. Three reports per participant are
    coded in two parts with different codes, so the any-part rule is exercised. Rater 1 leaves out one
    code of participant E's report of day 2 and has one extra "no answer" part; rater 2 never gives
    "belonging", adds "reflection" on day 3, marks one whole report "no answer" and has one row whose
    text matches no report.
    """
    from quali_coding.dataset_adapters import civic as adapter

    columns = _single_coder_columns(root)
    index = adapter._COLUMNS.index
    layouts = {layout[0]: layout for layout in adapter._RELIABILITY_LAYOUTS}
    width = max(index(layout[5][-1]) for layout in layouts.values()) + 1

    def place(row: list, prefix: str, values: dict[str, object]) -> None:
        _, person, day, unit, text, code_columns, no_answer, open_code = layouts[prefix]
        slots = [c for c in code_columns if c not in {no_answer, open_code}]
        for column, value in zip((person, day, unit, text, no_answer, open_code), values["fields"]):
            row[index(column)] = value
        for column, value in zip(slots, values["codes"]):
            row[index(column)] = value

    header = [None] * width
    for name, prefix in SINGLE_CODERS.items():
        place(header, prefix, {"fields": [f"{prefix}{s}" for s in ("id", "dat", "row", "con", "na", "offenes")],
                               "codes": list(columns[name].values())})
    by_key = {(person, day): (text, positive) for person, day, text, positive in reports}
    coded = {"rater_1": "EFGH", "rater_2": "FGHI"}
    rows = [header]
    for name, prefix in SINGLE_CODERS.items():
        def row(person: str, day: int, text: str, unit: int | None, given: list[str], no_answer: int = 0) -> list:
            values = [None] * width
            serial = (date(2030, 1, day) - EPOCH).days
            place(values, prefix, {"fields": [f"fictional-{person}", serial, unit, text, no_answer, None],
                                   "codes": [int(code in given) for code in columns[name]]})
            return values
        for person in coded[name]:
            for day in range(1, 13):
                text, positive = by_key[person, day]
                given = list(positive)
                if name == "rater_1" and (person, day) == ("E", 2):
                    given = given[1:]
                if name == "rater_2":
                    given = [code for code in given if code != "belonging"] + (["reflection"] if day == 3 else [])
                if name == "rater_2" and person == "I" and day == 12:
                    rows.append(row(person, day, text, None, [], no_answer=1))
                elif day in (1, 4, 7) and len(given) > 1:
                    half = len(given) // 2
                    rows.append(row(person, day, text, 1, given[:half]))
                    rows.append(row(person, day, text, 2, given[half:]))
                else:
                    rows.append(row(person, day, text, None, given))
        if name == "rater_1":
            text, _ = by_key["E", 5]
            rows.append(row("E", 5, text, 2, [], no_answer=1))
        else:
            rows.append(row("I", 6, "Tagesnotiz I: ein Text, der zu keinem Bericht gehört.", None, ["sports"]))
    return rows
