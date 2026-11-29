"""Determine Civic code eligibility from human ratings on the eligible reports."""

from .collection_policy import integer_setting


MINIMUM_YES_REPORTS = integer_setting("Civic-Minimum-Yes-Reports")


def low_support_codes(positive_counts: dict[str, int], minimum_yes_reports: int = MINIMUM_YES_REPORTS) -> dict[str, int]:
    if type(minimum_yes_reports) is not int or minimum_yes_reports < 1:
        raise ValueError("The minimum number of Yes reports must be a positive integer")
    return {code: count for code, count in positive_counts.items() if count < minimum_yes_reports}
