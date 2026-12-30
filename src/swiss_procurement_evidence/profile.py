"""Anpassbare Einstellungen der KI-Aufgaben («Customizing»). Nichts davon ist Recht oder Entscheid, alles ist Konfiguration.

Standardwerte stehen hier; eine Datei (`SPE_PROFILE_FILE`, JSON) überschreibt einzelne Werte. Die Datei enthält keine Geheimnisse
und keine Projektdaten, darf also im Git der Installation liegen. Unbekannte Felder werden abgelehnt (Tippfehler fallen auf).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from pydantic import Field, ValidationError, field_validator

from .schemas import DataClass, Strict

TASKS = ("derive_requirements", "check_requirements", "draft_section", "answer_question")
ANSWER_KINDS = ("bestaetigt", "praezisiert", "verweis", "offen", "aenderung_noetig")


class Profile(Strict):
    # Bis zu dieser Textmenge (Zeichen) bekommt das Modell alle Quellen auf einmal; darüber wird gesucht oder in Fenster geteilt.
    long_context_chars: int = Field(default=60000, ge=2000, le=2_000_000)
    top_k: int = Field(default=12, ge=1, le=50)  # Treffer je Suche
    max_windows: int = Field(default=6, ge=1, le=50)  # Modellaufrufe beim Ableiten über grosse Bestände
    max_requirements: int = Field(default=30, ge=1, le=200)  # Anforderungen je Prüfauftrag
    max_items: int = Field(default=40, ge=1, le=200)  # Ergebnisse je Aufruf
    thinking: Optional[bool] = None  # Denkmodus des Modells; None = Servervorgabe
    categories: list[str] = Field(
        default_factory=lambda: ["funktional", "nicht_funktional", "betrieb", "sicherheit", "datenschutz", "rahmenbedingung"],
        min_length=1, max_length=20,
    )
    # Welche Dokumentarten als Quelle dienen. Offerten und Fragen gehören nicht dazu (eigene Aufgaben, später).
    source_kinds: list[str] = Field(default_factory=lambda: ["pflichtenheft", "anhang", "qa", "sonstiges"], min_length=1)
    # Fragen von Anbietern (answer_question). Die Fragen sind vor der Übergabe anonymisiert, geprüft und von Hand
    # freigegeben worden; die Anwendung bestätigt das mit `released`. Welche Datenklasse die freigegebenen Fragen für die
    # Zugriffsprüfung haben, ist Sache der Installation. `require_release` abzuschalten ist nur für Tests mit
    # erfundenen Fragen gedacht.
    max_questions: int = Field(default=20, ge=1, le=100)  # Fragen je Aufruf
    question_class: DataClass = DataClass.K1
    require_release: bool = True
    # Nicht zugelassene Antwortarten werden «offen».
    answer_kinds: list[str] = Field(default_factory=lambda: list(ANSWER_KINDS), min_length=1)
    cluster_overlap: float = Field(default=0.6, ge=0.2, le=1.0)  # Wortüberlappung, ab der Fragen als ähnlich gelten
    cluster_cosine: float = Field(default=0.9, ge=0.5, le=1.0)  # Vektorähnlichkeit, ab der Fragen als ähnlich gelten
    extra_instructions: dict[str, str] = Field(default_factory=dict)  # je Aufgabe ein Zusatz zur Anweisung (Terminologie, Stil)

    @field_validator("extra_instructions")
    @classmethod
    def _known_tasks(cls, value: dict[str, str]) -> dict[str, str]:
        for task, text in value.items():
            if task not in TASKS:
                raise ValueError(f"Unbekannte Aufgabe «{task}», erlaubt: {', '.join(TASKS)}")
            if len(text) > 1500:
                raise ValueError(f"Zusatzanweisung für «{task}» ist länger als 1500 Zeichen.")
        return value

    @field_validator("answer_kinds")
    @classmethod
    def _known_kinds(cls, value: list[str]) -> list[str]:
        unknown = [kind for kind in value if kind not in ANSWER_KINDS]
        if unknown or "offen" not in value:
            raise ValueError(f"Antwortarten: nur {', '.join(ANSWER_KINDS)} erlaubt, «offen» muss dabei sein.")
        return value

    @field_validator("categories")
    @classmethod
    def _short_categories(cls, value: list[str]) -> list[str]:
        if any(not item.strip() or len(item) > 40 for item in value):
            raise ValueError("Kategorien dürfen nicht leer und höchstens 40 Zeichen lang sein.")
        return value


def load(env: dict[str, str] | None = None) -> Profile:
    """Profil aus `SPE_PROFILE_FILE` (falls gesetzt) auf die Standardwerte legen. Fehler nennen die Datei, nie ihren Inhalt."""
    env = dict(os.environ) if env is None else env
    path = env.get("SPE_PROFILE_FILE", "").strip()
    if not path:
        return Profile()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return Profile.model_validate(data)
    except (OSError, ValueError, ValidationError) as error:
        detail = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()) if isinstance(
            error, ValidationError) else type(error).__name__
        raise ValueError(f"Profil-Datei {path} ist unbrauchbar ({detail}).") from None
