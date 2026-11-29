from pathlib import Path

from quali_coding.paths import find_dataset_directory


def test_default_dataset_directory_is_inside_the_repository(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("QUALI_DATASET_DIR", raising=False)
    repository = tmp_path / "standalone"

    assert find_dataset_directory(repository) == repository / "data" / "datasets" / "Quali_Trends"


def test_explicit_dataset_directory_takes_precedence(tmp_path, monkeypatch) -> None:
    configured = tmp_path / "other_dataset"
    monkeypatch.setenv("QUALI_DATASET_DIR", str(configured))

    assert find_dataset_directory(Path("/standalone")) == configured
