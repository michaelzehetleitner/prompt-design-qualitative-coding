"""DOCX-Extraktion der Interview-Transkripte (nur Standardbibliothek)."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from study_common.coder_common import normalize_ws, sha256_bytes, sha256_text
from quali_coding.paths import INTERVIEW_DIR

_DOCX_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
_INTERVIEW_RE = re.compile(r"^ID_(?P<id>\d+)_extrahiert\.docx$")
_LEGACY_INTERVIEW_RE = re.compile(r"^ID_(?P<id>\d+)_extrahieren\.docx$")


@dataclass(frozen=True)
class Transcript:
    interview_id: str
    path: Path
    source_sha256: str
    source_text_hash: str
    text: str
    paragraph_count: int
    word_count: int


def docx_text(path: Path) -> tuple[str, int]:
    """Extrahiert Absatztext aus einer DOCX nur mit der Standardbibliothek."""
    return _docx_text(path.read_bytes())


def _docx_text(data: bytes) -> tuple[str, int]:
    with ZipFile(BytesIO(data)) as archive:
        xml = archive.read("word/document.xml")
    root = ET.fromstring(xml)
    paragraphs: list[str] = []
    for para in root.findall(".//w:p", _DOCX_NS):
        parts = [node.text or "" for node in para.findall(".//w:t", _DOCX_NS)]
        text = "".join(parts).strip()
        if text:
            paragraphs.append(text)
    return "\n\n".join(paragraphs), len(paragraphs)


def iter_interview_paths(
    interview_dir: Path = INTERVIEW_DIR, *, include_legacy: bool = False,
) -> Iterable[Path]:
    for path in sorted(interview_dir.glob("*.docx")):
        if path.name.startswith("~$"):
            continue
        if _INTERVIEW_RE.match(path.name) or (include_legacy and _LEGACY_INTERVIEW_RE.match(path.name)):
            yield path


def transcript_from_docx(path: Path) -> Transcript:
    match = _INTERVIEW_RE.match(path.name) or _LEGACY_INTERVIEW_RE.match(path.name)
    if not match:
        raise ValueError(f"kein Interview-Extrakt-Dateiname: {path.name}")
    data = path.read_bytes()
    text, paragraph_count = _docx_text(data)
    return Transcript(
        interview_id=match.group("id"),
        path=path,
        source_sha256=sha256_bytes(data),
        source_text_hash=sha256_text(normalize_ws(text)),
        text=text,
        paragraph_count=paragraph_count,
        word_count=len(text.split()),
    )
