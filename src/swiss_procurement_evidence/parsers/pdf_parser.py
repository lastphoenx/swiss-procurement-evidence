"""PDF mit Textschicht: je Seite Absätze. Scans (keine Textschicht) werden gemeldet, nicht gelesen."""
from __future__ import annotations

import re

import pypdfium2 as pdfium

from ..errors import Rejected
from . import Piece

MAX_PAGES = 2000


def parse(data: bytes) -> tuple[list[Piece], int]:
    """Gibt (Stücke, Anzahl Seiten ohne Text) zurück."""
    try:
        document = pdfium.PdfDocument(data)
    except Exception as error:
        raise Rejected("PDF konnte nicht gelesen werden.", "format_nicht_unterstuetzt") from error
    if len(document) > MAX_PAGES:
        raise Rejected(f"PDF hat mehr als {MAX_PAGES} Seiten.", "archiv_zu_gross")
    pieces: list[Piece] = []
    empty = 0
    for index in range(len(document)):
        textpage = document[index].get_textpage()
        text = textpage.get_text_range().replace("\r\n", "\n").strip()
        if not text:
            empty += 1
            continue
        paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
        if len(paragraphs) == 1:
            paragraphs = _by_lines(text)
        pieces.extend(Piece(" ".join(p.split()), page=index + 1) for p in paragraphs)
    return pieces, empty


def _by_lines(text: str, size: int = 700) -> list[str]:
    """Ohne Leerzeilen: Zeilen zu Blöcken von höchstens `size` Zeichen zusammenfassen."""
    blocks, current = [], ""
    for line in text.split("\n"):
        if current and len(current) + len(line) > size:
            blocks.append(current)
            current = ""
        current = f"{current} {line}".strip()
    if current:
        blocks.append(current)
    return blocks
