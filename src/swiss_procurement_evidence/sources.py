"""Quellen für die KI-Aufgaben: welche Anker das Modell sehen darf, wie sie in Fenster passen, wie gezielt gesucht wird."""
from __future__ import annotations

from collections.abc import Sequence

from . import docstore, index, search
from .errors import Conflict, Forbidden, NotFound, TooLarge
from .policy import PolicyError
from .prompts import line
from .schemas import Anchor, DataClass
from .store import Context, audit, project_key


def load_pool(ctx: Context, project_id: str, project_ref: str, document_ids: Sequence[str] | None) -> list[Anchor]:
    """Anker der neuesten Version jedes geeigneten Dokuments. Prüft die Datenklasse jedes beteiligten Dokuments."""
    rows = docstore.current_rows(ctx, project_id, ctx.profile.source_kinds, document_ids)
    if document_ids and not rows:
        raise NotFound("Keines der angegebenen Dokumente ist als Quelle verwendbar.")
    if not rows:
        raise Conflict("Im Projekt gibt es keine importierten Dokumente, die als Quelle dienen.", "keine_quellen")
    for document in {doc.id: doc for _, doc in rows}.values():
        try:
            ctx.policy.ensure_allowed(DataClass(document.data_class))
        except PolicyError as error:
            audit(ctx, project_ref, "aufgabe abgelehnt", "projekt", project_id, {"grund": "datenklasse"})
            ctx.db.commit()
            raise Forbidden(str(error), "datenklasse") from None
    dek = project_key(ctx, project_id)
    return [docstore.to_out(row, doc.id, dek) for row, doc in rows]


def windows(anchors: Sequence[Anchor], budget: int) -> list[list[Anchor]]:
    """Anker der Reihe nach in Fenster mit höchstens `budget` Zeichen packen (ein zu langer Anker steht allein)."""
    result: list[list[Anchor]] = []
    size = 0
    for anchor in anchors:
        length = len(line(anchor)) + 1
        if not result or size + length > budget:
            result.append([])
            size = 0
        result[-1].append(anchor)
        size += length
    return result


def single_window(pool: Sequence[Anchor], budget: int) -> list[Anchor] | None:
    packed = windows(pool, budget)
    return packed[0] if len(packed) == 1 else None


def retrieve(ctx: Context, project_id: str, query: str, pool: Sequence[Anchor]) -> list[Anchor]:
    """Treffer der Suche (Wortstämme und Vektoren), beschränkt auf die erlaubten Anker, in Dokumentreihenfolge."""
    index.require(ctx)
    found = search.search(ctx, project_id, query, limit=50, current_only=True)
    hits = [hit["anchor"]["anchor_id"] for hit in found["hits"]]
    allowed = {anchor.anchor_id: anchor for anchor in pool}
    top = [anchor_id for anchor_id in hits if anchor_id in allowed][: ctx.profile.top_k]
    order = {anchor.anchor_id: number for number, anchor in enumerate(pool)}
    return [allowed[anchor_id] for anchor_id in sorted(top, key=order.__getitem__)]


def too_many_windows(count: int, limit: int) -> TooLarge:
    return TooLarge(
        f"Die Unterlagen sind zu umfangreich ({count} Fenster, erlaubt {limit}). Bitte weniger Dokumente auswählen "
        "oder das Thema mit einer Suche eingrenzen.", "zu_umfangreich",
    )
