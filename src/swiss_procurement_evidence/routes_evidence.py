"""Endpunkte für Index, Suche, Seitenbild und Nachweisprotokoll (M2a). Projektkennung immer im Pfad, wie in `app.py`."""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import Field

from . import index, protocol, protocol_docx, protocol_html, search, store
from .errors import NotFound
from .schemas import Claim, Strict
from .store import audit

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
NO_STORE = {"Cache-Control": "no-store"}


class SearchRequest(Strict):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=50)
    current_only: bool = True  # nur die jeweils neueste Version eines Dokuments


class ProtocolRequest(Strict):
    title: str = Field(min_length=1, max_length=200)
    claims: list[Claim] = Field(max_length=protocol.MAX_CLAIMS)
    allowed_anchor_ids: list[str] = Field(max_length=2000)
    prepared_by: str = Field(default="", max_length=120)  # Bezeichnung, z. B. «KI-Entwurf»
    approved_by: str = Field(default="", max_length=120)  # Rolle oder Name aus der Anwendung
    approved_on: Optional[date] = None


def add(router: APIRouter, context) -> None:
    @router.post("/{project_id}/versions/{version_id}/index")
    def build_index(project_id: str, version_id: str) -> dict:
        with context() as ctx:
            return index.index_version(ctx, project_id, version_id)

    @router.get("/{project_id}/versions/{version_id}/index")
    def index_status(project_id: str, version_id: str) -> dict:
        with context() as ctx:
            return index.status(ctx, project_id, version_id)

    @router.post("/{project_id}/search")
    def find(project_id: str, body: SearchRequest) -> dict:
        with context() as ctx:
            return search.search(ctx, project_id, body.query, body.limit, body.current_only)

    @router.get("/{project_id}/anchors/{anchor_id}/image")
    def anchor_image(project_id: str, anchor_id: str) -> Response:
        """Seitenbild einer PDF-Fundstelle (gelb markiert, soweit auffindbar). Andere Dateitypen haben keins."""
        with context() as ctx:
            store.get_project(ctx, project_id)
            found = protocol.anchor_image(ctx, project_id, anchor_id)
            if found is None:
                raise NotFound("Für diese Fundstelle gibt es kein Seitenbild (nur PDF mit Seitenangabe).")
            png, marked = found
            return Response(png, media_type="image/png", headers={**NO_STORE, "X-Marked": str(marked).lower()})

    @router.post("/{project_id}/protocol")
    def make_protocol(
        project_id: str, body: ProtocolRequest, format: Literal["html", "docx"] = Query(default="html"),
    ) -> Response:
        with context() as ctx:
            project = store.get_project(ctx, project_id)
            result = protocol.collect(
                ctx, project_id, project.external_ref, body.title, body.claims, body.allowed_anchor_ids,
                body.prepared_by, body.approved_by, body.approved_on,
            )
            sources = sum(len(item.sources) for item in result.items)
            audit(ctx, project.external_ref, "protokoll erzeugt", "projekt", project_id,
                  {"aussagen": len(result.items), "belege": sources, "format": format})
            ctx.db.commit()
        if format == "docx":
            return Response(
                protocol_docx.to_docx(result), media_type=DOCX,
                headers={**NO_STORE, "Content-Disposition": 'attachment; filename="nachweisprotokoll.docx"'},
            )
        return Response(protocol_html.to_html(result), media_type="text/html; charset=utf-8", headers=NO_STORE)


