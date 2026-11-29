import pytest

from quali_coding.preregistration.quote_check import quote_status, unmatched_word_similarity


@pytest.mark.parametrize(("quote", "target", "similarity"), [
    ("We packed boxes for the library.", "Then we packed books for the library. It rained.", 5 / 6),
    ("alpha gamma", "alpha beta gamma", 2 / 3),
    ("alpha beta gamma", "alpha gamma", 2 / 3),
    ("first last", "first other words in between last", 0.5),
    ("I’m glad!", "I'm glad.", 1),
    ("nothing similar", "other words here", 0),
    ("…", "words are here", 0),
])
def test_similarity_uses_the_closest_contiguous_word_span(quote, target, similarity):
    assert quote_status(quote, target) == "unmatched"
    assert unmatched_word_similarity(quote, target) == pytest.approx(similarity)
