"""Ein- und Ausgaben der KI-Aufgaben. Die Modell-Ausgaben sind eng gefasst; die API-Antwort ist für die Anwendung gedacht."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field

from .schemas import SCHEMA_VERSION, Strict

# --- Ausgaben des Modells (alle Felder Pflicht, damit «strict» im JSON-Schema gilt) ---


class Quote(Strict):
    anchor_id: str
    quote: str  # wörtlich aus der Quelle
    relation: Literal["supports", "contradicts"]


class DerivedItem(Strict):
    text: str
    category: str
    obligation: Literal["muss", "soll", "kann"]
    evidence: list[Quote]


class DeriveOut(Strict):
    items: list[DerivedItem]


class CheckedItem(Strict):
    ref: str
    verdict: Literal["belegt", "widerspruch", "nicht_belegt"]
    note: str
    evidence: list[Quote]


class CheckOut(Strict):
    checks: list[CheckedItem]


class DraftSentence(Strict):
    text: str
    evidence: list[Quote]


class DraftOut(Strict):
    sentences: list[DraftSentence]


# --- Aufträge der Anwendung ---


class TaskBase(Strict):
    document_ids: Optional[list[str]] = Field(default=None, max_length=200)  # leer = alle geeigneten Dokumente des Projekts
    mode: Literal["auto", "gesamt", "suche"] = "auto"


class DeriveRequest(TaskBase):
    focus: str = Field(default="", max_length=500)  # optional: Thema, auf das sich das Ableiten richtet


class RequirementIn(Strict):
    ref: str = Field(min_length=1, max_length=60)  # Kennung in der Anwendung (z. B. Nummer)
    text: str = Field(min_length=1, max_length=1500)


class CheckRequest(TaskBase):
    requirements: list[RequirementIn] = Field(min_length=1, max_length=200)


class DraftRequest(TaskBase):
    title: str = Field(min_length=1, max_length=200)
    purpose: str = Field(default="", max_length=1000)  # worüber der Abschnitt Auskunft geben soll


# --- Antwort ---


class EvidenceOut(Strict):
    anchor_id: str
    quote: str
    relation: Literal["supports", "contradicts"]
    document_id: str
    version_id: str
    page: Optional[int] = None
    section: Optional[str] = None
    cell: Optional[str] = None


class ResultItem(Strict):
    index: int
    text: str
    kind: str = ""  # Kategorie (Ableiten) oder Urteil (Prüfen)
    ref: Optional[str] = None  # Kennung der geprüften Anforderung
    obligation: Optional[str] = None
    status: Literal["belegt", "widerspruch", "unbelegt"]
    confidence: Optional[Literal["hoch", "mittel", "niedrig"]] = None  # Regel aus prüfbaren Merkmalen, keine Wahrscheinlichkeit
    note: str = ""
    evidence: list[EvidenceOut] = Field(default_factory=list)


class TaskResult(Strict):
    task: str
    draft: Literal[True] = True  # immer ein Entwurf bis zur menschlichen Freigabe
    schema_version: str = SCHEMA_VERSION
    prompt_version: str
    module_version: str
    chat_model: str
    mode: Literal["gesamt", "fenster", "suche"]
    sources: dict[str, int]
    items: list[ResultItem]
    dropped: int = 0  # Vorschläge, die die Prüfung nicht bestanden haben und nicht angezeigt werden
    issue_counts: dict[str, int] = Field(default_factory=dict)
    allowed_anchor_ids: list[str]  # Anker, die das Modell sehen durfte; zusammen mit den Belegen für `/protocol` verwendbar
