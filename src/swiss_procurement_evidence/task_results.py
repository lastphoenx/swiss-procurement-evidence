"""Aus den Modell-Ausgaben werden geprüfte Ergebnisse. Jede Aussage läuft durch den Validator (ohne Modell, nicht abschaltbar).

Regeln: Abgeleitete Anforderungen, die die Prüfung nicht bestehen, werden nicht angezeigt (nur gezählt). Bei der Prüfung wird ein
nicht gedecktes Urteil zu «unbelegt». Im Entwurf bleibt ein nicht gedeckter Satz sichtbar, aber ohne Beleg und als «unbelegt»
markiert.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping

from .profile import Profile
from .schemas import Anchor, Claim, Evidence, Issue, Relation
from .task_schemas import CheckedItem, DerivedItem, DraftSentence, EvidenceOut, Quote, RequirementIn, ResultItem
from .text import normalize
from .validator import validate_claims

MAX_QUOTE = 600  # längere Zitate gelten als Abschreiben ganzer Absätze und werden nicht angenommen


def evidence_of(quotes: list[Quote], relation: str | None = None) -> list[Evidence]:
    return [
        Evidence(anchor_id=q.anchor_id, quote=q.quote[:MAX_QUOTE], relation=Relation(q.relation))
        for q in quotes if relation is None or q.relation == relation
    ]


def out_of(evidence: list[Evidence], anchors: Mapping[str, Anchor]) -> list[EvidenceOut]:
    result = []
    for e in evidence:
        a = anchors[e.anchor_id]
        result.append(EvidenceOut(
            anchor_id=a.anchor_id, quote=e.quote, relation=e.relation.value, document_id=a.document_id,
            version_id=a.version_id, page=a.page, section=a.section, cell=a.cell,
        ))
    return result


def confidence(status: str, evidence: list[Evidence]) -> str:
    """Regel aus prüfbaren Merkmalen, keine Wahrscheinlichkeit: zwei Fundstellen = hoch, eine = mittel, keine = niedrig."""
    if status == "unbelegt":
        return "niedrig"
    supporting = {e.anchor_id for e in evidence if e.relation == Relation.supports}
    return "hoch" if len(supporting) >= 2 else "mittel"


def _by_claim(issues: list[Issue]) -> dict[int, list[Issue]]:
    grouped: dict[int, list[Issue]] = {}
    for issue in issues:
        grouped.setdefault(issue.claim_index, []).append(issue)
    return grouped


def _count(issues: list[Issue]) -> Counter:
    return Counter(issue.code for issue in issues)


def derived(
    items: list[DerivedItem], anchors: Mapping[str, Anchor], allowed: Collection[str], profile: Profile
) -> tuple[list[ResultItem], int, Counter]:
    kept = [(item, [e for e in evidence_of(item.evidence, "supports")]) for item in items if item.text.strip()]
    claims = [Claim(text=item.text.strip(), status="supported", evidence=ev) for item, ev in kept]
    issues = validate_claims(claims, anchors, allowed)
    bad = _by_claim(issues)
    result, seen = [], set()
    for number, (item, ev) in enumerate(kept):
        key = normalize(item.text)
        if number in bad or key in seen:
            continue
        seen.add(key)
        category = item.category if item.category in profile.categories else "sonstiges"
        result.append(ResultItem(
            index=len(result) + 1, text=item.text.strip(), kind=category, obligation=item.obligation, status="belegt",
            confidence=confidence("belegt", ev), evidence=out_of(ev, anchors),
        ))
    return result[: profile.max_items], len(items) - len(result), _count(issues)


def checked(
    items: list[CheckedItem], requirements: list[RequirementIn], anchors: Mapping[str, Anchor], allowed: Collection[str]
) -> tuple[list[ResultItem], Counter]:
    by_ref: dict[str, CheckedItem] = {}
    for item in items:
        by_ref.setdefault(item.ref, item)
    claims, answers = [], []
    for requirement in requirements:
        answer = by_ref.get(requirement.ref)
        answers.append(answer)
        if answer is None or answer.verdict == "nicht_belegt":
            claims.append(Claim(text=requirement.text, status="insufficient"))
        elif answer.verdict == "belegt":
            claims.append(Claim(text=requirement.text, status="supported", evidence=evidence_of(answer.evidence, "supports")))
        else:  # Der Widerspruch braucht ein wörtliches Zitat mit relation «contradicts»; die Zahlenprüfung gilt hier nicht
            claims.append(Claim(text=answer.note or requirement.text, status="insufficient",
                                evidence=evidence_of(answer.evidence, "contradicts")))
    issues = validate_claims(claims, anchors, allowed)
    bad = _by_claim(issues)
    counts = _count(issues)
    result = []
    for number, (requirement, answer, claim) in enumerate(zip(requirements, answers, claims, strict=True), start=1):
        status, note, evidence = "unbelegt", "", []
        if answer is None:
            counts["KEINE_ANTWORT"] += 1
            note = "Dazu liegt kein Ergebnis vor (keine passende Quelle oder keine Antwort)."
        elif answer.verdict != "nicht_belegt" and (number - 1) not in bad and claim.evidence:
            status, note, evidence = ("belegt" if answer.verdict == "belegt" else "widerspruch"), answer.note, claim.evidence
        elif answer.verdict != "nicht_belegt":
            note = "Das Urteil des Modells hat die Prüfung der Zitate nicht bestanden."
        result.append(ResultItem(
            index=number, text=requirement.text, ref=requirement.ref, kind=answer.verdict if answer else "nicht_belegt",
            status=status, confidence=confidence(status, evidence), note=note, evidence=out_of(evidence, anchors),
        ))
    return result, counts


def drafted(
    sentences: list[DraftSentence], anchors: Mapping[str, Anchor], allowed: Collection[str], profile: Profile
) -> tuple[list[ResultItem], Counter]:
    kept = [s for s in sentences if s.text.strip()][: profile.max_items]
    claims = [Claim(text=s.text.strip(), status="supported", evidence=evidence_of(s.evidence, "supports")) for s in kept]
    issues = validate_claims(claims, anchors, allowed)
    bad = _by_claim(issues)
    result = []
    for number, claim in enumerate(claims):
        ok = number not in bad
        evidence = claim.evidence if ok else []
        result.append(ResultItem(
            index=number + 1, text=claim.text, status="belegt" if ok else "unbelegt", confidence=confidence(
                "belegt" if ok else "unbelegt", evidence), evidence=out_of(evidence, anchors),
            note="" if ok else "Kein gültiger Beleg: Satz von Hand prüfen oder streichen.",
        ))
    return result, _count(issues)
