"""Parser: zerlegen ein Dokument in Textstücke mit Fundstelle. Jedes Stück wird später ein Anker."""
from __future__ import annotations

import re
from dataclasses import dataclass

LIMIT = 1500


@dataclass
class Piece:
    text: str
    page: int | None = None
    section: str | None = None
    cell: str | None = None


def split_long(piece: Piece, limit: int = LIMIT) -> list[Piece]:
    """Teilt zu lange Stücke an Satzenden, ohne Text zu verlieren."""
    text = " ".join(piece.text.split())
    if len(text) <= limit:
        return [Piece(text, piece.page, piece.section, piece.cell)] if text else []
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        while len(sentence) > limit:
            head, sentence = sentence[:limit], sentence[limit:]
            if current:
                parts.append(current)
                current = ""
            parts.append(head)
        if current and len(current) + 1 + len(sentence) > limit:
            parts.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return [Piece(part, piece.page, piece.section, piece.cell) for part in parts]


def normalize(pieces: list[Piece]) -> list[Piece]:
    out: list[Piece] = []
    for piece in pieces:
        out.extend(split_long(piece))
    return out
