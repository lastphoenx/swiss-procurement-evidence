"""Technischer Validator: prüft ohne Modell, ob jede Aussage wirklich belegt ist."""
from __future__ import annotations

from typing import Collection, Mapping

from .schemas import Anchor, Claim, Issue, Relation
from .text import normalize, numbers


def check_quote(quote: str, anchor_text: str) -> bool:
    """Das Zitat muss (nach Normalisierung) wörtlich im Anker stehen. Ein leeres Zitat zählt nie."""
    needle = normalize(quote)
    return bool(needle) and needle in normalize(anchor_text)


def validate_claims(claims: list[Claim], anchors: Mapping[str, Anchor], allowed_anchor_ids: Collection[str]) -> list[Issue]:
    """Prüft jede Aussage gegen die Anker, die für diese Aufgabe freigegeben sind.

    - UNKNOWN_ANCHOR / UNAUTHORIZED_ANCHOR: harte Fehler (Anker existiert nicht, gehört nicht zum Auftrag).
    - QUOTE_NOT_FOUND: das Zitat steht nicht wörtlich im Anker.
    - NUMBER_MISMATCH: die Aussage nennt eine Zahl, die in keinem stützenden Zitat vorkommt.
    - NO_SUPPORTING_EVIDENCE: «supported» ohne stützenden Beleg.
    """
    issues: list[Issue] = []
    allowed = set(allowed_anchor_ids)
    for index, claim in enumerate(claims):
        supporting_quotes: list[str] = []
        for evidence in claim.evidence:
            anchor = anchors.get(evidence.anchor_id)
            if anchor is None:
                issues.append(Issue(code="UNKNOWN_ANCHOR", claim_index=index, anchor_id=evidence.anchor_id))
                continue
            if evidence.anchor_id not in allowed:
                issues.append(Issue(code="UNAUTHORIZED_ANCHOR", claim_index=index, anchor_id=evidence.anchor_id))
                continue
            if not check_quote(evidence.quote, anchor.text):
                issues.append(Issue(code="QUOTE_NOT_FOUND", claim_index=index, anchor_id=evidence.anchor_id))
                continue
            if evidence.relation == Relation.supports:
                supporting_quotes.append(evidence.quote)
        if claim.status == "supported":
            if not supporting_quotes:
                issues.append(Issue(code="NO_SUPPORTING_EVIDENCE", claim_index=index))
                continue
            missing = numbers(claim.text) - numbers(" ".join(supporting_quotes))
            if missing:
                issues.append(Issue(code="NUMBER_MISMATCH", claim_index=index, detail=", ".join(sorted(missing))))
    return issues
