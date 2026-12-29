"""XLSX: je nichtleere Zeile ein Stück «Kopf: Wert; …». Formeln werden mit dem Zellwert festgehalten, nichts wird ausgeführt."""
from __future__ import annotations

import io

import openpyxl
from openpyxl.utils import get_column_letter

from ..errors import Rejected
from . import Piece

MAX_ROWS = 20000
MAX_COLS = 60


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def parse(data: bytes) -> list[Piece]:
    try:
        formulas = openpyxl.load_workbook(io.BytesIO(data), data_only=False, keep_vba=False)
        values = openpyxl.load_workbook(io.BytesIO(data), data_only=True, keep_vba=False)
    except Exception as error:
        raise Rejected("XLSX konnte nicht gelesen werden.", "format_nicht_unterstuetzt") from error
    pieces: list[Piece] = []
    for sheet in formulas.worksheets:
        shown = values[sheet.title]
        header: list[str] | None = None
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, MAX_ROWS), max_col=min(sheet.max_column, MAX_COLS)):
            cells = [(cell, _text(shown[cell.coordinate].value)) for cell in row]
            if not any(text for _, text in cells):
                continue
            if header is None:
                header = [text or get_column_letter(cell.column) for cell, text in cells]
                continue
            parts = []
            for (cell, text), name in zip(cells, header, strict=False):
                formula = cell.value if isinstance(cell.value, str) and cell.value.startswith("=") else None
                if text or formula:
                    parts.append(f"{name}: {text}" + (f" (Formel {formula})" if formula else ""))
            first, last = row[0].coordinate, row[-1].coordinate
            pieces.append(Piece("; ".join(parts), section=sheet.title, cell=f"{first}:{last}"))
    return pieces
