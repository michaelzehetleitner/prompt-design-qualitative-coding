"""Verify model quotations against the target without using context or human ratings."""
from functools import lru_cache
import re


_QUOTE_MARKS = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "‚": "'"})
_WORD = re.compile(r"[^\W_]+(?:['\-][^\W_]+)*")


def _normalise(value: str) -> str:
    return " ".join(value.casefold().translate(_QUOTE_MARKS).split())


def quote_status(quote: str | None, target: str) -> str:
    if quote is None:
        return "not requested"
    if quote.strip().casefold() == "no passage":
        return "no passage"

    # Preserve punctuation and match whole words rather than accepting part of a word.
    needle = re.escape(_normalise(quote))
    found = re.search(r"(?<!\w)" + needle + r"(?!\w)", _normalise(target))
    return "verbatim" if found else "unmatched"


def _best_span(quote: list[str], target: list[str], penalty: int, unit: int) -> tuple[int, int]:
    """Minimise unit * edit_count - penalty * span_length over contiguous spans."""
    # A free start anywhere in the target and a minimum over end positions
    # implement substring alignment. Break cost ties in favour of longer spans.
    previous = [(0, 0)] * (len(target) + 1)
    for i, word in enumerate(quote, 1):
        row = [(i * unit, 0)]
        for j, candidate in enumerate(target, 1):
            left, deletion, diagonal = row[-1], previous[j], previous[j - 1]
            row.append(min(
                (left[0] + unit - penalty, left[1] - 1),
                (deletion[0] + unit, deletion[1]),
                (diagonal[0] + unit * (word != candidate) - penalty, diagonal[1] - 1),
            ))
        previous = row
    cost, negative_length = min(previous)
    length = -negative_length
    return (cost + penalty * length) // unit, length


@lru_cache(maxsize=256)
def unmatched_word_similarity(quote: str, target: str) -> float:
    """Maximise 1 - word edits / longer length over contiguous target spans."""
    quoted_words = _WORD.findall(_normalise(quote))
    source_words = _WORD.findall(_normalise(target))
    if not set(quoted_words).intersection(source_words):
        return 0.0

    # Dividing the distance by max(quote length, span length) is equivalent
    # to taking the smaller of the two ratios with those denominators.
    edits, _ = _best_span(quoted_words, source_words, 0, 1)
    best = edits / len(quoted_words)
    # Optimise edits / span length using integer comparisons. Each improvement
    # strictly lowers the ratio until no span beats it.
    numerator, denominator = 1, 1
    while numerator:
        edits, length = _best_span(quoted_words, source_words, numerator, denominator)
        if not length or edits * denominator >= length * numerator:
            break
        numerator, denominator = edits, length
    return 1.0 - min(best, numerator / denominator)
