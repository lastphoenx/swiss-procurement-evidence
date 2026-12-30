"""Suche: Wortstämme (Volltext) und Vektoren, zusammengeführt durch Reciprocal Rank Fusion. Kein Reranker."""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text

from . import docstore
from .embedding import embed_queries
from .index import TABLE, config_id, require, vector_literal
from .schemas import Anchor
from .store import Context, get_project

POOL = 50  # Kandidaten je Verfahren
RRF_K = 60

CURRENT_ONLY = """AND version_id IN (
    SELECT v.id FROM document_versions v WHERE v.project_id = :p AND v.number = (
        SELECT max(number) FROM document_versions w WHERE w.document_id = v.document_id))"""


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion: jede Liste gibt 1/(k+Rang) an einen Treffer. Gleichstand: kleinere Kennung zuerst."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + position)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


def _fulltext(ctx: Context, project_id: str, query: str, current_only: bool) -> list[str]:
    sql = (
        f"SELECT anchor_id FROM {TABLE}, websearch_to_tsquery('german', :q) AS query "
        f"WHERE project_id = :p AND tsv @@ query {CURRENT_ONLY if current_only else ''} "
        "ORDER BY ts_rank_cd(tsv, query) DESC, anchor_id LIMIT :n"
    )
    return list(ctx.db.execute(text(sql), {"p": project_id, "q": query, "n": POOL}).scalars())


def _vectors(ctx: Context, project_id: str, query: str, current_only: bool) -> list[str]:
    vector = embed_queries(ctx.gateway, [query])[0]
    sql = (
        f"SELECT anchor_id FROM {TABLE} WHERE project_id = :p AND config = :c {CURRENT_ONLY if current_only else ''} "
        "ORDER BY embedding <=> CAST(:e AS vector), anchor_id LIMIT :n"
    )
    params = {"p": project_id, "c": config_id(ctx), "e": vector_literal(vector), "n": POOL}
    return list(ctx.db.execute(text(sql), params).scalars())


def search(ctx: Context, project_id: str, query: str, limit: int = 10, current_only: bool = True) -> dict:
    """Treffer mit Klartext, Quelle und Verfahren. Ohne Modell nur Volltext. Nur Anker dieses Projekts."""
    get_project(ctx, project_id)
    require(ctx)
    lists: dict[str, list[str]] = {"volltext": _fulltext(ctx, project_id, query, current_only)}
    if ctx.gateway is not None and ctx.embed_model:
        lists["vektor"] = _vectors(ctx, project_id, query, current_only)
    fused = rrf(list(lists.values()))[:limit]
    anchors = docstore.anchors_by_ids(ctx, project_id, [anchor_id for anchor_id, _ in fused])
    hits = []
    for anchor_id, score in fused:
        anchor: Anchor | None = anchors.get(anchor_id)
        if anchor is None:  # Indexzeile ohne Anker (sollte nicht vorkommen): überspringen
            continue
        hits.append({
            "anchor": anchor.model_dump(), "score": round(score, 5),
            "found_by": [name for name, ranking in lists.items() if anchor_id in ranking],
        })
    return {"query_modes": list(lists), "hits": hits}
