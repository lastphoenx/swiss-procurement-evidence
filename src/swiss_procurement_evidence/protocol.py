"""Nachweisprotokoll, Daten: je Aussage Quelle, Zitat, Seitenbild oder Auszug und das Ergebnis der maschinellen Prüfung.

Das Protokoll wird bei Bedarf erzeugt und nicht gespeichert; es enthält nur, was schon im Projekt liegt.
Ausgabe als HTML (`protocol_html.py`) oder Word (`protocol_docx.py`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from . import __version__, crypto, docstore, render
from .schemas import Anchor, Claim, Issue
from .store import Context, project_key
from .validator import validate_claims

MAX_CLAIMS = 50


@dataclass
class Source:
    anchor: Anchor
    quote: str
    relation: str
    document_title: str
    version_number: int
    sha256: str
    image_png: bytes | None = None
    image_marked: bool = False
    pseudonymized: bool = False
    context: list[tuple[str, bool]] = field(default_factory=list)  # (Text, ist der Anker selbst)


@dataclass
class Item:
    claim: Claim
    issues: list[Issue]
    sources: list[Source]


@dataclass
class Protocol:
    title: str
    project_ref: str
    items: list[Item]
    created_at: datetime
    prepared_by: str = ""
    approved_by: str = ""
    approved_on: date | None = None
    version: str = __version__


def location(anchor: Anchor) -> str:
    parts = [f"Seite {anchor.page}"] if anchor.page else []
    if anchor.cell:
        parts.append(f"Zellen {anchor.cell}")
    if anchor.section:
        parts.append(anchor.section)
    return ", ".join(parts) or "ohne Seitenangabe"


def _pdf_of(ctx: Context, project_id: str, sha256: str) -> bytes:
    blob = ctx.vault.get(project_id, sha256)
    return crypto.decrypt(project_key(ctx, project_id), blob, f"file:{project_id}:{sha256}")


def _image(ctx: Context, project_id: str, anchor: Anchor, version) -> tuple[bytes, bool]:
    """Seite als PNG. Bei pseudonymisiertem Text passt die Suche im Original nicht: dann ohne Markierung."""
    text = None if version.pseudonymized else anchor.text
    return render.page_png(_pdf_of(ctx, project_id, version.sha256), anchor.page, text)


def anchor_image(ctx: Context, project_id: str, anchor_id: str) -> tuple[bytes, bool] | None:
    """Seitenbild zu einem Anker. None, wenn die Version kein PDF ist oder der Anker keine Seite hat."""
    anchor = docstore.get_anchor(ctx, project_id, anchor_id)
    version, _ = docstore.version_with_document(ctx, project_id, anchor.version_id)
    if version.mime != "application/pdf" or not anchor.page:
        return None
    return _image(ctx, project_id, anchor, version)


def _source(ctx: Context, project_id: str, anchor: Anchor, quote: str, relation: str) -> Source:
    version, document = docstore.version_with_document(ctx, project_id, anchor.version_id)
    title = crypto.decrypt_text(project_key(ctx, project_id), document.title, f"title:{project_id}")
    source = Source(anchor, quote, relation, title, version.number, version.sha256, pseudonymized=version.pseudonymized)
    if version.mime == "application/pdf" and anchor.page:
        source.image_png, source.image_marked = _image(ctx, project_id, anchor, version)
    else:
        near = docstore.neighbours(ctx, project_id, anchor.anchor_id, 1, 1)
        source.context = [(item.text, item.anchor_id == anchor.anchor_id) for item in near]
    return source


def collect(
    ctx: Context, project_id: str, project_ref: str, title: str, claims: list[Claim], allowed: list[str],
    prepared_by: str = "", approved_by: str = "", approved_on: date | None = None,
) -> Protocol:
    wanted = {e.anchor_id for claim in claims for e in claim.evidence} | set(allowed)
    anchors = docstore.anchors_by_ids(ctx, project_id, sorted(wanted))
    issues = validate_claims(claims, anchors, allowed)
    items = []
    for number, claim in enumerate(claims):
        sources = [
            _source(ctx, project_id, anchors[e.anchor_id], e.quote, e.relation.value)
            for e in claim.evidence if e.anchor_id in anchors
        ]
        items.append(Item(claim, [issue for issue in issues if issue.claim_index == number], sources))
    return Protocol(title, project_ref, items, datetime.now(timezone.utc), prepared_by, approved_by, approved_on)
