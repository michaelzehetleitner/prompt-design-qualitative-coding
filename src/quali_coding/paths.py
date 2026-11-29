"""Zentrale Pfade für Datensatzeingaben und erzeugte Experimentdateien."""
from __future__ import annotations

import os
from pathlib import Path

# Repo-Root aus der src-Layout-Position ableiten (src/quali_coding/…).
ROOT = Path(__file__).resolve().parents[2]
CODEBOOK_DIR = ROOT / "codebook"
DATA_DIR = ROOT / "data"


def find_dataset_directory(repository_root: Path = ROOT) -> Path:
    """Quali-Trends-Datensatz: QUALI_DATASET_DIR, sonst data/datasets/Quali_Trends in diesem Repo."""
    override = os.environ.get("QUALI_DATASET_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return repository_root / "data" / "datasets" / "Quali_Trends"


DATASET_DIR = find_dataset_directory()
CONTRACT_PATH = CODEBOOK_DIR / "rating_contract.json"
INTERVIEW_DIR = DATASET_DIR / "interviews"
