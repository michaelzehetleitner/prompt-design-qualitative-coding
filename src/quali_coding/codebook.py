"""Codebook-Ladeschicht: Kodiervertrag (JSON).

Das Codebook ist die von Nicht-Techniker:innen bearbeitbare Oberfläche;
dieses Modul validiert nur die Form und gibt die Inhalte unverändert weiter.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quali_coding.paths import CONTRACT_PATH


def load_contract(path: Path = CONTRACT_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        contract = json.load(handle)
    _validate_contract_shape(contract)
    return contract


def _validate_contract_shape(contract: Mapping[str, Any]) -> None:
    required = {"contract_version", "schema_version", "items", "aspects"}
    missing = sorted(required - set(contract))
    if missing:
        raise ValueError(f"Kodiervertrag ohne Pflichtschlüssel: {', '.join(missing)}")
    item_ids = [item.get("id") for item in contract["items"]]
    if len(item_ids) != len(set(item_ids)):
        raise ValueError("Item-IDs im Kodiervertrag müssen eindeutig sein")
    aspect_ids = [aspect.get("id") for aspect in contract["aspects"]]
    if len(aspect_ids) != len(set(aspect_ids)):
        raise ValueError("Aspekt-IDs im Kodiervertrag müssen eindeutig sein")
