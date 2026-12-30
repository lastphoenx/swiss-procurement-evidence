"""Fragen von Anbietern: ähnliche Fragen gruppieren (ohne Modell, deterministisch) und Hinweise für die menschliche Prüfung.

Gruppiert wird über die Wortüberlappung und, wenn ein Embedding-Modell eingerichtet ist, zusätzlich über die Vektorähnlichkeit.
Die Hinweise ersetzen keine Prüfung; sie zeigen, wo Antworten gemeinsam angeschaut werden sollten.
"""
from __future__ import annotations

import re

from . import embedding
from .gateway import GatewayError
from .store import Context
from .task_schemas import Cluster, Hint, QuestionIn, ResultItem
from .text import normalize

_STOP = {
    "dass", "eine", "einer", "einen", "einem", "eines", "oder", "auch", "wird", "werden", "sind", "wurde", "kann", "können",
    "sich", "nicht", "diese", "dieser", "dieses", "dazu", "bitte", "gemäss", "welche", "welcher", "welches", "wie", "wer",
    "bezüglich", "betreffend", "frage", "wir", "uns", "ihre", "ihr", "der", "die", "das", "und", "von", "für", "mit", "auf",
}
ANSWERED = {"bestaetigt", "praezisiert", "verweis"}


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"\w+", normalize(text)) if len(word) >= 4 and word not in _STOP}


def _find(parent: list[int], item: int) -> int:
    while parent[item] != item:
        parent[item] = parent[parent[item]]
        item = parent[item]
    return item


def _vectors(ctx: Context, texts: list[str]) -> list[list[float]] | None:
    if ctx.gateway is None or not ctx.embed_model:
        return None
    try:
        return embedding.embed_documents(ctx.gateway, texts)
    except GatewayError:
        return None  # nur Wortüberlappung; die Gruppierung ist eine Hilfe, kein Muss


def cluster(ctx: Context, questions: list[QuestionIn]) -> list[Cluster]:
    """Gruppen mit mindestens zwei ähnlichen Fragen, nummeriert in der Reihenfolge der ersten Frage."""
    texts = [q.text for q in questions]
    tokens = [_tokens(text) for text in texts]
    vectors = _vectors(ctx, texts) if len(texts) > 1 else None
    parent = list(range(len(texts)))
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            union = tokens[i] | tokens[j]
            overlap = len(tokens[i] & tokens[j]) / len(union) if union else 0.0
            cosine = sum(a * b for a, b in zip(vectors[i], vectors[j], strict=True)) if vectors else 0.0
            if overlap >= ctx.profile.cluster_overlap or cosine >= ctx.profile.cluster_cosine:
                parent[_find(parent, j)] = _find(parent, i)
    groups: dict[int, list[str]] = {}
    for number, question in enumerate(questions):
        groups.setdefault(_find(parent, number), []).append(question.ref)
    return [Cluster(id=n, refs=refs) for n, refs in enumerate((g for g in groups.values() if len(g) > 1), start=1)]


def hints(items: list[ResultItem], clusters: list[Cluster]) -> list[Hint]:
    by_ref = {item.ref: item for item in items}
    result = []
    for group in clusters:
        kinds = {by_ref[ref].answer_kind for ref in group.refs if ref in by_ref}
        if len(kinds) > 1 and (kinds & ANSWERED or "aenderung_noetig" in kinds):
            result.append(Hint(
                code="UNEINHEITLICH", refs=group.refs,
                text="Ähnliche Fragen wurden unterschiedlich beantwortet. Bitte gemeinsam prüfen und einheitlich antworten.",
            ))
    changing = [item.ref for item in items if item.answer_kind == "aenderung_noetig" and item.ref]
    if changing:
        result.append(Hint(
            code="AENDERUNG_NOETIG", refs=changing,
            text="Diese Fragen lassen sich nur mit einer Änderung der Ausschreibung beantworten. Das braucht eine förmliche "
                 "Prüfung und Genehmigung; es ist keine Antwort an die Anbieter.",
        ))
    return result
