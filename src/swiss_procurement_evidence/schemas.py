"""Vertrag (v1): alle Ein- und Ausgaben sind streng typisiert; unbekannte Felder werden abgelehnt."""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DataClass(str, Enum):
    """Datenklassen: K0 öffentlich, K1 intern, K2 vertraulich, K3 geheim."""

    K0 = "K0"
    K1 = "K1"
    K2 = "K2"
    K3 = "K3"

    @property
    def rank(self) -> int:
        return int(self.value[1])


class Anchor(Strict):
    """Eine nachprüfbare Fundstelle in einer Dokumentversion."""

    anchor_id: str
    document_id: str
    version_id: str
    text: str
    text_hash: str
    page: Optional[int] = None
    section: Optional[str] = None
    cell: Optional[str] = None


class Relation(str, Enum):
    supports = "supports"
    contradicts = "contradicts"
    insufficient = "insufficient"
    conflicting = "conflicting"


class Evidence(Strict):
    anchor_id: str
    quote: str
    relation: Relation


class Claim(Strict):
    """Eine minimale, überprüfbare Aussage. «supported» braucht mindestens einen stützenden Beleg."""

    text: str
    status: Literal["supported", "insufficient"]
    evidence: list[Evidence] = Field(default_factory=list)


class AnswerKind(str, Enum):
    """Art einer Antwort auf eine Lieferantenfrage. Nur «aenderung_noetig» führt zu einem Änderungsvorschlag."""

    bestaetigt = "bestaetigt"
    praezisiert = "praezisiert"
    verweis = "verweis"
    offen = "offen"
    aenderung_noetig = "aenderung_noetig"


class Issue(Strict):
    code: Literal["UNKNOWN_ANCHOR", "UNAUTHORIZED_ANCHOR", "QUOTE_NOT_FOUND", "NUMBER_MISMATCH", "NO_SUPPORTING_EVIDENCE"]
    claim_index: int
    anchor_id: Optional[str] = None
    detail: str = ""

    @property
    def blocking(self) -> bool:
        """Harte Fehler: Sicherheits- oder Datenfehler untersuchen, Ergebnis nicht anzeigen."""
        return self.code in ("UNKNOWN_ANCHOR", "UNAUTHORIZED_ANCHOR")


class Confidence(Strict):
    """Keine Prozentzahl ohne Kalibrierung. Stufe nur aus prüfbaren Merkmalen."""

    state: Literal["not_calibrated"] = "not_calibrated"
    level: Optional[Literal["hoch", "mittel", "niedrig"]] = None
