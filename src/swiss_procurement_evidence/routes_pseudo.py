"""Anonymisierungs-Entwurf für Texte der Anwendung (zum Beispiel Fragen von Anbietern, die vertraulich sind).

Der Dienst rechnet nur: nichts wird gespeichert, kein Modell wird gefragt, im Audit stehen nur Zahlen. Das Ergebnis ist ein
Entwurf; die Anwendung zeigt ihn, ein Mensch prüft und bessert nach und gibt erst dann frei.
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import Field

from . import pseudo, store
from .schemas import Strict
from .store import audit


class TextIn(Strict):
    ref: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=1, max_length=2000)


class PseudonymizeRequest(Strict):
    texts: list[TextIn] = Field(min_length=1, max_length=100)
    # Begriff -> Ersatz, zum Beispiel Firmenname -> «Anbieter 1»
    terms: dict[str, str] = Field(default_factory=dict, max_length=500)
    detect_pii: bool = True  # Personen und Kontaktangaben erkennen (braucht das Paket swiss-pii-anonymizer)


def add(router: APIRouter, context) -> None:
    @router.post("/{project_id}/pseudonymize")
    def pseudonymize(project_id: str, body: PseudonymizeRequest) -> dict:
        with context() as ctx:
            project = store.get_project(ctx, project_id)
            pseudo.check_available(body.terms, body.detect_pii)
            items, term_hits, pii_hits = [], 0, 0
            for entry in body.texts:
                text, terms_found, pii_found = pseudo.apply(entry.text, body.terms, body.detect_pii)
                items.append({"ref": entry.ref, "text": text, "term_hits": terms_found, "pii_hits": pii_found})
                term_hits, pii_hits = term_hits + terms_found, pii_hits + pii_found
            audit(ctx, project.external_ref, "pseudonymisiert", "projekt", project_id, {
                "texte": len(items), "begriffe": term_hits, "personenangaben": pii_hits,
            })
            ctx.db.commit()
            return {"draft": True, "items": items}
