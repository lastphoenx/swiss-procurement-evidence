"""Datenklassen-Richtlinie: was darf an welches Modell?"""
from __future__ import annotations

from dataclasses import dataclass

from .schemas import DataClass


class PolicyError(Exception):
    pass


@dataclass(frozen=True)
class Policy:
    """`max_class`: höchste Datenklasse, die dieses Modell sehen darf. `local_only`: nur Endpunkte der Allowlist."""

    max_class: DataClass = DataClass.K0
    local_only: bool = True

    def ensure_allowed(self, document_class: DataClass) -> None:
        if document_class.rank > self.max_class.rank:
            raise PolicyError(
                f"Datenklasse {document_class.value} ist für dieses Modell nicht freigegeben (höchstens {self.max_class.value})."
            )
