"""A comparison view with numbered raters and an independent consensus."""

from itertools import count

from quali_coding.dataset_adapters.schema import VERSION, validate_normalized_group


# The three spreadsheet codes in each row have the same meaning in Table S3.
_CIVIC_LABELS = (
    ("context", "leisure", "eleisure ileisure conLeis"),
    ("context", "school", "eschool ischool conSchool"),
    ("context", "university", "euni iuni conUni"),
    ("context", "media", "esm ism conMedia"),
    ("context", "work", "ework iwork conWork"),
    ("interaction", "family", "efam ifam intFam"),
    ("interaction", "friends", "efrie ifrie intFriend"),
    ("interaction", "partner", "elove ilove intLove"),
    ("interaction", "colleagues", "ecoll icoll intColl"),
    ("interaction", "housemates", "ewg iwg intLiv"),
    ("interaction", "teachers", "eteach iteach intTeach"),
    ("interaction", "clients", "eclient iclient intClien"),
    ("interaction", "acquaintances", "erandom irandom intRand"),
    ("activity", "environmental_stimulus", "eenvi ienv enviro"),
    ("activity", "formal_participation", "eformal iform behForm"),
    ("activity", "activism", "eactiv iactive behActive"),
    ("activity", "civic_engagement", "eciveng iciveng behCiveng"),
    ("activity", "studying", "elearn ilearn behStudy"),
    ("activity", "teaching", "elehren ilehren behTeach"),
    ("activity", "sports", "sport isport behSport"),
    ("activity", "shopping", "eshop ishop behShop"),
    ("activity", "other_activity", "eother iother behOther"),
    ("activity", "passive_information_seeking", "eread iread behRead"),
    ("activity", "conversation", "edis idiscuss behDis"),
    ("activity", "reflection", "ethink ithink behThink"),
    ("activity", "active_information_seeking", "eexpl iexpl expl"),
    ("emotion", "negative", "enegem inegemo negem"),
    ("emotion", "positive", "eposem iposemo posem"),
    ("identity", "belonging", "ecomit icom pid"),
    ("identity", "connectedness", "esocid isocid socid"),
    ("motivation", "internal", "eim iim motivated"),
    ("motivation", "external", "eem iem extmotivated"),
    ("motivation", "private_reasons", "epriv ipg privatereason"),
    ("motivation", "chosen_break", "everzicht iverzicht activereason"),
    ("topic", "societal", "esociety isociety topSoc"),
    ("topic", "political", "epolitic ipolitic topPol"),
    ("topic", "other_topic", "esonst isonstiges topOther"),
    ("response", "no_civic_moment", "eng ing notfelt"),
)
_CIVIC_CODES = {
    alias: (category, code)
    for category, code, aliases in _CIVIC_LABELS
    for alias in aliases.split()
}
_FIXED_RATER_NUMBERS = {
    "civic-identity": {"i": 1, "e": 2},
    "quali-trends": {"rater_a": 1, "rater_b": 2},
}


def _codes(dataset: str, values: list[str] | None) -> list[dict] | None:
    if values is None:
        return None
    mapping = _CIVIC_CODES if dataset == "civic-identity" else {}
    codes = []
    for value in values:
        category, code = mapping.get(value, (None, value))
        codes.append({"category": category, "code": code})
    return codes


def _decision(dataset: str, annotation: dict) -> dict:
    decision = {
        "task": "content" if dataset == "civic-identity" else annotation["question_id"],
        "codes": _codes(dataset, annotation["values"]),
    }
    details = annotation.get("details", {})
    number = details.get("meaning_unit_index_as_stored")
    if isinstance(number, str) and number.isdecimal():
        decision["meaning_unit"] = int(number)
    if "passages" in annotation:
        decision["passages"] = annotation["passages"]
    decision["source"] = {
        "location": annotation["source"],
        "annotation_id": annotation["id"],
        "question_id": annotation["question_id"],
        "codes": annotation["values"],
    }
    if "rater_id" in annotation:
        decision["source"]["rater_id"] = annotation["rater_id"]
    if details:
        decision["details"] = details
    return decision


def _rater_numbers(dataset: str, source_ids: set[str]) -> dict[str, int]:
    fixed = _FIXED_RATER_NUMBERS.get(dataset, {})
    available = (number for number in count(1) if number not in fixed.values())
    return fixed | {source: next(available) for source in sorted(source_ids - fixed.keys())}


def normalize_unit(dataset: str, unit: dict, *, rater_numbers: dict | None = None) -> dict:
    """Separate individual decisions, consensus and other reference types."""
    by_rater: dict[str, list[dict]] = {}
    consensus = []
    other = []
    for annotation in unit["annotations"]:
        decision = _decision(dataset, annotation)
        reference = annotation["reference"]
        if reference == "individual":
            by_rater.setdefault(annotation["rater_id"], []).append(decision)
        elif reference == "consensus":
            consensus.append(decision)
        else:
            other.append({"reference": reference, **decision})

    if rater_numbers is None:
        rater_numbers = _rater_numbers(dataset, set(by_rater))
    raters = [{"rater": rater_numbers[rater], "decisions": decisions} for rater, decisions in by_rater.items()]
    result = {key: value for key, value in unit.items() if key != "annotations"}
    result["raters"] = sorted(raters, key=lambda item: item["rater"])
    result["consensus"] = consensus or None
    result["other_references"] = other
    return result


def normalize_group(result: dict) -> dict:
    """Convert the validated source export into the comparison schema."""
    dataset = result["dataset"]
    tasks = result["questions"]
    if dataset == "civic-identity":
        tasks = {"content": tasks["consensus_content"]}
    units = result["group"]["units"]
    rater_numbers = _rater_numbers(dataset, {
        annotation["rater_id"]
        for unit in units for annotation in unit["annotations"] if annotation["reference"] == "individual"
    })
    export = {
        **{key: value for key, value in result.items() if key != "questions"},
        "schema_version": VERSION,
        "tasks": {
            key: {**task, "options": _codes(dataset, task["options"])}
            for key, task in tasks.items()
        },
        "group": {
            **result["group"],
            "units": [normalize_unit(dataset, unit, rater_numbers=rater_numbers) for unit in units],
        },
    }
    validate_normalized_group(export)
    return export
