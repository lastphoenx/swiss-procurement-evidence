"""Textnormalisierung für den Zitatvergleich und für Zahlen."""
from __future__ import annotations

import re
import unicodedata

_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"'})
_DASHES = re.compile(r"[‐‑‒–—−]")
_NUMBER = re.compile(r"\d+(?:[.,'’]\d+)*")


def normalize(text: str) -> str:
    """Unicode-Normalform, einheitliche Anführungszeichen und Striche, ein Leerzeichen, Kleinschreibung."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    return " ".join(_DASHES.sub("-", text).split()).casefold()


def numbers(text: str) -> set[str]:
    """Zahlen in einheitlicher Schreibweise: 850'000 -> 850000, 3,5 -> 3.5."""
    found = set()
    for token in _NUMBER.findall(unicodedata.normalize("NFKC", text)):
        token = token.replace("'", "").replace("’", "")
        found.add(token.replace(",", "."))
    return found
