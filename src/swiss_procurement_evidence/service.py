"""Importablauf: prüfen → lesen → pseudonymisieren → Anker erzeugen → verschlüsselt speichern."""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from . import crypto, docstore, pseudo, quarantine
from .errors import Forbidden, Rejected
from .parsers import Piece, docx_parser, normalize, pdf_parser, text_parser, xlsx_parser
from .schemas import DataClass
from .store import Context, audit, get_project, project_key

MIME = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf", "txt": "text/plain", "abschnitte": "application/json",
}


@dataclass
class ImportRequest:
    kind: str
    data_class: DataClass
    title: str
    filename: str = ""
    data: bytes | None = None
    sections: list[dict] | None = None
    document_id: str | None = None
    effective_at: date | None = None
    supersedes_version_id: str | None = None
    terms: Mapping[str, str] = field(default_factory=dict)
    pseudonymize: bool = False
    max_bytes: int = 50 * 1024 * 1024
    max_store_class: DataClass = DataClass.K2


def _read(request: ImportRequest) -> tuple[str, bytes, list[Piece], int]:
    """Gibt (Typ, Rohbytes für den Hash, Stücke, Seiten ohne Text) zurück."""
    if request.sections is not None:
        import json

        raw = json.dumps(request.sections, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return "abschnitte", raw, text_parser.parse_sections(request.sections), 0
    if request.data is None:
        raise Rejected("Weder Datei noch Abschnitte übergeben.", "leer")
    kind = quarantine.inspect(request.data, request.filename, max_bytes=request.max_bytes)
    if kind == "docx":
        return kind, request.data, docx_parser.parse(request.data), 0
    if kind == "xlsx":
        return kind, request.data, xlsx_parser.parse(request.data), 0
    if kind == "pdf":
        pieces, empty = pdf_parser.parse(request.data)
        return kind, request.data, pieces, empty
    return kind, request.data, text_parser.parse_text(request.data), 0


def import_document(ctx: Context, project_id: str, request: ImportRequest) -> dict:
    project = get_project(ctx, project_id)
    if request.data_class.rank > request.max_store_class.rank:
        audit(ctx, project.external_ref, "import abgelehnt", "dokument", "-", {"grund": "datenklasse"})
        ctx.db.commit()
        raise Forbidden(f"Datenklasse {request.data_class.value} wird nicht gespeichert.", "datenklasse")
    pseudo.check_available(request.terms, request.pseudonymize)
    try:
        kind, raw, pieces, empty_pages = _read(request)
    except (Rejected, Forbidden) as error:
        audit(ctx, project.external_ref, "import abgelehnt", "dokument", "-", {"grund": error.code})
        ctx.db.commit()
        raise
    sha = hashlib.sha256(raw).hexdigest()
    document = docstore.find_or_create_document(
        ctx, project_id, request.kind, request.data_class.value, request.title, request.document_id
    )
    existing = docstore.version_by_hash(ctx, document.id, sha)
    if existing is not None:
        ctx.db.commit()
        return _summary(document.id, existing, duplicate=True)
    docstore.check_supersedes(ctx, project_id, request.supersedes_version_id)
    pieces = normalize(pieces)
    term_hits = pii_hits = 0
    if request.terms or request.pseudonymize:
        processed = []
        for piece in pieces:
            text, terms_n, pii_n = pseudo.apply(piece.text, request.terms, request.pseudonymize)
            section = pseudo.apply(piece.section, request.terms, request.pseudonymize)[0] if piece.section else None
            term_hits, pii_hits = term_hits + terms_n, pii_hits + pii_n
            processed.append(Piece(text, piece.page, section, piece.cell))
        pieces = processed
    status = "importiert" if pieces else "nicht_unterstuetzt"
    version = docstore.add_version(
        ctx, document, sha256=sha, mime=MIME[kind], size=len(raw), effective_at=request.effective_at,
        supersedes_id=request.supersedes_version_id, status=status, pseudonymized=bool(request.terms or request.pseudonymize),
        term_hits=term_hits, pii_hits=pii_hits, pieces=pieces,
    )
    if request.data is not None:
        ctx.vault.put(project_id, sha, crypto.encrypt(project_key(ctx, project_id), request.data, f"file:{project_id}:{sha}"))
    audit(ctx, project.external_ref, "dokument importiert", "version", version.id, {
        "typ": kind, "anker": len(pieces), "seiten_ohne_text": empty_pages, "begriffe": term_hits, "personen": pii_hits,
        "status": status, "datenklasse": request.data_class.value,
    })
    ctx.db.commit()
    return _summary(document.id, version, empty_pages=empty_pages)


def _summary(document_id: str, version, duplicate: bool = False, empty_pages: int = 0) -> dict:
    return {
        "document_id": document_id, "version_id": version.id, "version": version.number, "status": version.status,
        "anchors": version.anchor_count, "duplicate": duplicate, "pages_without_text": empty_pages,
        "pseudonymized": version.pseudonymized, "term_replacements": version.term_hits, "pii_findings": version.pii_hits,
    }
