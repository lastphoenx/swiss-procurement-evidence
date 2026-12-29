"""Text und strukturierte Abschnitte (z.B. das selbst erzeugte Pflichtenheft der Anwendung)."""
from __future__ import annotations

import re
from collections.abc import Iterable

from . import Piece


def parse_text(data: bytes) -> list[Piece]:
    text = data.decode("utf-8").replace("\r\n", "\n")
    return [Piece(" ".join(block.split())) for block in re.split(r"\n\s*\n", text) if block.strip()]


def parse_sections(items: Iterable[dict]) -> list[Piece]:
    return [Piece(item["text"], page=item.get("page"), section=item.get("section")) for item in items if item["text"].strip()]
