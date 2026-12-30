"""Verifier für Antworten auf Fragen von Anbietern (ohne Modell, nicht abschaltbar).

Regeln: Jede Antwort ausser «offen» ist eine Aussage und läuft durch den Validator (wörtliches Zitat, Zahlen gedeckt, Anker
erlaubt). Besteht sie nicht, wird die Frage zu «offen»; der Text des Modells wird dann nicht angezeigt. Ohne Ergebnis des Modells,
mit nicht zugelassener Antwortart oder mit unbekannter Kennung gilt ebenfalls «offen». Der Änderungsvorschlag bei
«aenderung_noetig» ist ein Vorschlag an Menschen und wird nicht als Tatsache belegt.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping

from .answer_text import NOTES
from .profile import Profile
from .schemas import Anchor, Claim
from .task_results import _by_claim, _count, confidence, evidence_of, out_of
from .task_schemas import AnswerItem, QuestionIn, ResultItem
from .validator import validate_claims

MAX_CHANGE = 1000


def answered(
    items: list[AnswerItem], questions: list[QuestionIn], anchors: Mapping[str, Anchor],
    allowed: Collection[str], profile: Profile,
) -> tuple[list[ResultItem], int, Counter]:
    by_ref: dict[str, AnswerItem] = {}
    for item in items:
        by_ref.setdefault(item.ref, item)
    claims, claim_of = [], {}
    for number, question in enumerate(questions):
        item = by_ref.get(question.ref)
        if item and item.kind != "offen" and item.kind in profile.answer_kinds and item.answer.strip():
            claim_of[number] = len(claims)
            claims.append(Claim(text=item.answer.strip(), status="supported", evidence=evidence_of(item.evidence, "supports")))
    issues = validate_claims(claims, anchors, allowed)
    bad = _by_claim(issues)
    counts = _count(issues)
    result, downgraded = [], 0
    for number, question in enumerate(questions):
        item = by_ref.get(question.ref)
        index = claim_of.get(number)
        if index is not None and index not in bad:
            claim = claims[index]
            change = item.change.strip()[:MAX_CHANGE] if item.kind == "aenderung_noetig" else ""
            note = NOTES["aenderung"] if item.kind == "aenderung_noetig" else ""
            if item.kind == "aenderung_noetig" and not change:
                note = NOTES["aenderung_ohne_text"]
            result.append(ResultItem(
                index=number + 1, text=claim.text, ref=question.ref, kind=item.kind, answer_kind=item.kind, status="belegt",
                confidence=confidence("belegt", claim.evidence), note=note, change=change or None,
                evidence=out_of(claim.evidence, anchors),
            ))
            continue
        if item is None:
            counts["KEINE_ANTWORT"] += 1
            note = NOTES["keine_antwort"]
        elif index is not None:
            downgraded += 1
            note = NOTES["geprueft"]
        elif item.kind != "offen" and item.kind not in profile.answer_kinds:
            counts["ART_NICHT_ZUGELASSEN"] += 1
            note = NOTES["art"]
        elif item.kind != "offen":
            counts["ANTWORT_LEER"] += 1
            downgraded += 1
            note = NOTES["leer"]
        else:
            note = NOTES["offen"]
        result.append(ResultItem(
            index=number + 1, text="", ref=question.ref, kind="offen", answer_kind="offen", status="unbelegt",
            confidence="niedrig", note=note,
        ))
    return result, downgraded, counts
