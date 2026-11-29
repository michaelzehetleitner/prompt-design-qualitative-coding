"""The release gate and the data origin in R/collection_policy.dcf, read by Python.

tests/r/test_release_gate.R checks the R readers with the same cases.
"""
from datetime import date, timedelta

import pytest

from quali_coding.preregistration.collection_policy import data_origin, release_gate

DOI = "https://doi.org/10.17605/OSF.IO/ABCDE"
OSF = "https://osf.io/abcde"
GATE = "Preregistration-Published"


@pytest.fixture
def policy_with(tmp_path):
    def write(gate: str, origin: str = "synthetic", extra: str = ""):
        path = tmp_path / "collection_policy.dcf"
        path.write_text(f"Study-Model: gpt-6-luna\n{GATE}: {gate}\nData-Origin: {origin}\n{extra}", encoding="utf-8")
        return path
    return write


def test_the_study_file_keeps_the_gate_off_and_the_data_invented():
    assert release_gate() is None and data_origin() == "synthetic"


def test_an_empty_entry_switches_the_gate_off(policy_with):
    assert release_gate(policy_with("")) is None and data_origin(policy_with("")) == "synthetic"


@pytest.mark.parametrize("address", [DOI, OSF])
def test_a_doi_or_osf_address_with_a_past_date_switches_the_gate_on(policy_with, address):
    assert release_gate(policy_with(f"{address} 2026-01-15")) == {"address": address, "date": "2026-01-15"}


def test_todays_date_is_accepted_and_tomorrows_refused(policy_with):
    today = date.today()
    assert release_gate(policy_with(f"{OSF} {today.isoformat()}"))["date"] == today.isoformat()
    with pytest.raises(ValueError, match="future"):
        release_gate(policy_with(f"{OSF} {(today + timedelta(days=1)).isoformat()}"))


@pytest.mark.parametrize("entry,message", [
    (f"{OSF} 9999-12-31", "future"),
    (f"{OSF} 2026-02-30", "calendar date"),
    ("TRUE", GATE),
    ("2026-01-15", GATE),
    ("http://osf.io/abcde 2026-01-15", GATE),
    (f"{DOI} 2026-01-15 published", GATE),
    (f"{DOI}  2026-01-15", GATE),
])
def test_anything_else_in_the_gate_is_refused(policy_with, entry, message):
    with pytest.raises(ValueError, match=message):
        release_gate(policy_with(entry))


def test_a_missing_or_repeated_gate_entry_is_refused(tmp_path, policy_with):
    missing = tmp_path / "missing.dcf"
    missing.write_text("Data-Origin: synthetic\n", encoding="utf-8")
    with pytest.raises(ValueError, match=GATE):
        release_gate(missing)
    with pytest.raises(ValueError, match=GATE):
        release_gate(policy_with("", extra=f"{GATE}: {OSF} 2026-01-15\n"))


def test_real_data_require_the_gate_and_only_synthetic_or_real_are_origins(policy_with):
    with pytest.raises(ValueError, match=GATE):
        data_origin(policy_with("", "real"))
    assert data_origin(policy_with(f"{OSF} 2026-01-15", "real")) == "real"
    assert data_origin(policy_with(f"{OSF} 2026-01-15", "synthetic")) == "synthetic"
    for origin in ("mixed", "Real"):
        with pytest.raises(ValueError, match="Data-Origin"):
            data_origin(policy_with("", origin))
    with pytest.raises(ValueError, match=GATE):
        data_origin(policy_with("TRUE", "synthetic"))
