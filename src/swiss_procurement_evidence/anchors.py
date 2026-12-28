"""Quellanker erzeugen."""
from __future__ import annotations

import hashlib
from typing import Iterable, Optional

from .schemas import Anchor
from .text import normalize


def text_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def make_anchor(
    document_id: str, version_id: str, number: int, text: str, *, page: Optional[int] = None,
    section: Optional[str] = None, cell: Optional[str] = None,
) -> Anchor:
    return Anchor(
        anchor_id=f"{document_id}-{version_id}-a{number:03d}", document_id=document_id, version_id=version_id,
        text=text, text_hash=text_hash(text), page=page, section=section, cell=cell,
    )


def anchors_from_sections(document_id: str, version_id: str, sections: Iterable[tuple[str, str]]) -> list[Anchor]:
    """Je (Abschnittsnummer, Text) ein Anker; leere Texte werden übersprungen."""
    return [
        make_anchor(document_id, version_id, number, text, section=section)
        for number, (section, text) in enumerate((item for item in sections if item[1].strip()), start=1)
    ]
