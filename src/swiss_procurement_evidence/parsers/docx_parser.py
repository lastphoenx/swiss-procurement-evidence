"""DOCX: Absätze und Tabellenzeilen in Dokumentreihenfolge, mit der zuletzt gesehenen Überschrift als Abschnitt."""
from __future__ import annotations

import io

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

from ..errors import Rejected
from . import Piece


def _heading(paragraph: Paragraph) -> bool:
    name = (paragraph.style.name if paragraph.style is not None else "").lower()
    return name.startswith(("heading", "überschrift", "titel", "title"))


def parse(data: bytes) -> list[Piece]:
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as error:  # beschädigte Datei, fehlende Teile
        raise Rejected("DOCX konnte nicht gelesen werden.", "format_nicht_unterstuetzt") from error
    pieces: list[Piece] = []
    section: str | None = None
    table_no = 0
    for element in document.element.body.iterchildren():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()
            if not text:
                continue
            if _heading(paragraph):
                section = text[:120]
            pieces.append(Piece(text, section=section))
        elif tag == "tbl":
            table_no += 1
            rows = Table(element, document).rows
            header = [cell.text.strip() for cell in rows[0].cells] if len(rows) > 1 else None
            for number, row in enumerate(rows[1:] if header else rows, start=2 if header else 1):
                cells = [cell.text.strip() for cell in row.cells]
                if not any(cells):
                    continue
                if header:
                    text = "; ".join(f"{h}: {c}" for h, c in zip(header, cells, strict=False) if c)
                else:
                    text = "; ".join(c for c in cells if c)
                pieces.append(Piece(text, section=section, cell=f"T{table_no}Z{number}"))
    return pieces
