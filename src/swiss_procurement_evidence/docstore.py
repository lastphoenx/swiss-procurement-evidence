"""Dokumente, Versionen und Anker. Jede Abfrage filtert nach Projekt: fremde Kennungen sind «nicht gefunden»."""
from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date

from sqlalchemy import func, select

from . import crypto
from .anchors import make_anchor
from .errors import NotFound
from .models import Anchor, Document, DocumentVersion
from .parsers import Piece
from .schemas import Anchor as AnchorOut
from .store import Context, project_key


def find_or_create_document(
    ctx: Context, project_id: str, kind: str, data_class: str, title: str, document_id: str | None
) -> Document:
    if document_id:
        found = ctx.db.scalar(select(Document).where(Document.id == document_id, Document.project_id == project_id))
        if found is None:
            raise NotFound("Dokument nicht gefunden.")
        return found
    document = Document(
        id=uuid.uuid4().hex[:12], project_id=project_id, kind=kind, data_class=data_class,
        title=crypto.encrypt_text(project_key(ctx, project_id), title, f"title:{project_id}"),
    )
    ctx.db.add(document)
    ctx.db.flush()
    return document


def version_by_hash(ctx: Context, document_id: str, sha256: str) -> DocumentVersion | None:
    query = select(DocumentVersion).where(DocumentVersion.document_id == document_id, DocumentVersion.sha256 == sha256)
    return ctx.db.scalar(query)


def check_supersedes(ctx: Context, project_id: str, version_id: str | None) -> None:
    if version_id and ctx.db.scalar(
        select(DocumentVersion.id).where(DocumentVersion.id == version_id, DocumentVersion.project_id == project_id)
    ) is None:
        raise NotFound("Die ersetzte Version wurde nicht gefunden.")


def add_version(
    ctx: Context, document: Document, *, sha256: str, mime: str, size: int, effective_at: date | None, supersedes_id: str | None,
    status: str, pseudonymized: bool, term_hits: int, pii_hits: int, pieces: Sequence[Piece],
) -> DocumentVersion:
    number = (ctx.db.scalar(select(func.max(DocumentVersion.number)).where(DocumentVersion.document_id == document.id)) or 0) + 1
    version = DocumentVersion(
        id=f"{document.id}-v{number}", document_id=document.id, project_id=document.project_id, number=number, sha256=sha256,
        mime=mime, size=size, effective_at=effective_at, supersedes_id=supersedes_id, status=status, pseudonymized=pseudonymized,
        term_hits=term_hits, pii_hits=pii_hits, anchor_count=len(pieces),
    )
    ctx.db.add(version)
    ctx.db.flush()
    dek = project_key(ctx, document.project_id)
    for ordinal, piece in enumerate(pieces, start=1):
        anchor = make_anchor(
            document.id, f"v{number}", ordinal, piece.text, page=piece.page, section=piece.section, cell=piece.cell
        )
        ctx.db.add(Anchor(
            anchor_id=anchor.anchor_id, project_id=document.project_id, version_id=version.id, ordinal=ordinal, page=piece.page,
            cell=piece.cell, text_hash=anchor.text_hash, text=crypto.encrypt_text(dek, piece.text, f"anchor:{anchor.anchor_id}"),
            section=crypto.encrypt_text(dek, piece.section, f"section:{anchor.anchor_id}") if piece.section else None,
        ))
    return version


def to_out(row: Anchor, document_id: str, dek: bytes) -> AnchorOut:
    return AnchorOut(
        anchor_id=row.anchor_id, document_id=document_id, version_id=row.version_id,
        text=crypto.decrypt_text(dek, row.text, f"anchor:{row.anchor_id}"), text_hash=row.text_hash, page=row.page, cell=row.cell,
        section=crypto.decrypt_text(dek, row.section, f"section:{row.anchor_id}") if row.section else None,
    )


def get_anchor(ctx: Context, project_id: str, anchor_id: str) -> AnchorOut:
    row = ctx.db.scalar(select(Anchor).where(Anchor.anchor_id == anchor_id, Anchor.project_id == project_id))
    if row is None:
        raise NotFound("Anker nicht gefunden.")
    return to_out(row, row.version_id.split("-v")[0], project_key(ctx, project_id))


def anchors_by_ids(ctx: Context, project_id: str, ids: Sequence[str]) -> dict[str, AnchorOut]:
    """Nur Anker dieses Projekts; unbekannte und fremde Kennungen fehlen im Ergebnis."""
    if not ids:
        return {}
    rows = ctx.db.scalars(select(Anchor).where(Anchor.project_id == project_id, Anchor.anchor_id.in_(list(ids)))).all()
    dek = project_key(ctx, project_id)
    return {row.anchor_id: to_out(row, row.version_id.split("-v")[0], dek) for row in rows}


def page_anchors(ctx: Context, project_id: str, version_id: str, offset: int, limit: int) -> list[AnchorOut]:
    version = ctx.db.scalar(
        select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.project_id == project_id)
    )
    if version is None:
        raise NotFound("Version nicht gefunden.")
    rows = ctx.db.scalars(
        select(Anchor)
        .where(Anchor.project_id == project_id, Anchor.version_id == version_id)
        .order_by(Anchor.ordinal).offset(offset).limit(limit)
    ).all()
    dek = project_key(ctx, project_id)
    return [to_out(row, version.document_id, dek) for row in rows]


def list_documents(ctx: Context, project_id: str) -> list[dict]:
    dek = project_key(ctx, project_id)
    result = []
    for document in ctx.db.scalars(select(Document).where(Document.project_id == project_id).order_by(Document.created_at)).all():
        versions = ctx.db.scalars(
            select(DocumentVersion).where(DocumentVersion.document_id == document.id, DocumentVersion.project_id == project_id)
            .order_by(DocumentVersion.number)
        ).all()
        result.append({
            "document_id": document.id, "kind": document.kind, "data_class": document.data_class,
            "title": crypto.decrypt_text(dek, document.title, f"title:{project_id}"),
            "versions": [{
                "version_id": v.id, "number": v.number, "sha256": v.sha256, "status": v.status, "anchors": v.anchor_count,
                "effective_at": v.effective_at.isoformat() if v.effective_at else None, "pseudonymized": v.pseudonymized,
            } for v in versions],
        })
    return result


def iter_texts(ctx: Context, project_id: str, version_id: str):
    """(anchor_id, Klartext) einer Version in Reihenfolge. Für den Index; nur innerhalb des Projekts."""
    dek = project_key(ctx, project_id)
    for row in ctx.db.scalars(
        select(Anchor).where(Anchor.project_id == project_id, Anchor.version_id == version_id).order_by(Anchor.ordinal)
    ):
        yield row.anchor_id, crypto.decrypt_text(dek, row.text, f"anchor:{row.anchor_id}")


def version_with_document(ctx: Context, project_id: str, version_id: str) -> tuple[DocumentVersion, Document]:
    version = ctx.db.scalar(
        select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.project_id == project_id)
    )
    if version is None:
        raise NotFound("Version nicht gefunden.")
    return version, ctx.db.get(Document, version.document_id)


def neighbours(ctx: Context, project_id: str, anchor_id: str, before: int, after: int) -> list[AnchorOut]:
    """Der Anker mit den Nachbarn davor und danach (gleiche Version), für den Auszug im Protokoll."""
    row = ctx.db.scalar(select(Anchor).where(Anchor.anchor_id == anchor_id, Anchor.project_id == project_id))
    if row is None:
        raise NotFound("Anker nicht gefunden.")
    dek = project_key(ctx, project_id)
    rows = ctx.db.scalars(
        select(Anchor).where(
            Anchor.project_id == project_id, Anchor.version_id == row.version_id,
            Anchor.ordinal >= row.ordinal - before, Anchor.ordinal <= row.ordinal + after,
        ).order_by(Anchor.ordinal)
    ).all()
    document_id = row.version_id.split("-v")[0]
    return [to_out(item, document_id, dek) for item in rows]


def current_rows(
    ctx: Context, project_id: str, kinds: Sequence[str], document_ids: Sequence[str] | None = None
) -> list[tuple[Anchor, Document]]:
    """Anker der neuesten importierten Version jedes Dokuments (Reihenfolge: Dokument, Position), noch verschlüsselt."""
    query = select(Document).where(Document.project_id == project_id, Document.kind.in_(list(kinds)))
    query = query.order_by(Document.created_at, Document.id)
    if document_ids is not None:
        query = query.where(Document.id.in_(list(document_ids)))
    result = []
    for document in ctx.db.scalars(query).all():
        version = ctx.db.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id, DocumentVersion.project_id == project_id,
                   DocumentVersion.status == "importiert")
            .order_by(DocumentVersion.number.desc()).limit(1)
        )
        if version is None:
            continue
        rows = ctx.db.scalars(
            select(Anchor).where(Anchor.project_id == project_id, Anchor.version_id == version.id).order_by(Anchor.ordinal)
        ).all()
        result.extend((row, document) for row in rows)
    return result
