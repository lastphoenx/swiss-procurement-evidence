"""REST-API v1. Aufgerufen nur von der Anwendung (z.B. pm-hub), mit Dienst-Token. Rechte der Benutzer prüft die Anwendung."""
from __future__ import annotations

import hmac
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError

from . import __version__, docstore, routes_evidence, routes_pseudo, routes_tasks, service, store
from .errors import Rejected, ServiceError, TooLarge
from .schemas import SCHEMA_VERSION, Anchor, Claim, DataClass, Issue, Strict
from .validator import validate_claims


class ValidateRequest(Strict):
    claims: list[Claim] = Field(max_length=200)
    anchors: list[Anchor] = Field(max_length=2000)
    allowed_anchor_ids: list[str]


class ProjectValidateRequest(Strict):
    claims: list[Claim] = Field(max_length=200)
    allowed_anchor_ids: list[str] = Field(max_length=2000)


class ValidateResponse(Strict):
    issues: list[Issue]
    blocked: bool


class ProjectCreate(Strict):
    external_ref: str = Field(min_length=1, max_length=120)
    retain_until: Optional[date] = None


class SectionIn(Strict):
    text: str = Field(max_length=20000)
    section: Optional[str] = Field(default=None, max_length=200)
    page: Optional[int] = None


class DocumentMeta(Strict):
    kind: Literal["pflichtenheft", "anhang", "frage", "offerte", "qa", "sonstiges"]
    data_class: DataClass
    title: str = Field(min_length=1, max_length=300)
    document_id: Optional[str] = None
    effective_at: Optional[date] = None
    supersedes_version_id: Optional[str] = None
    terms: dict[str, str] = Field(default_factory=dict, max_length=2000)
    pseudonymize: bool = False
    sections: Optional[list[SectionIn]] = Field(default=None, max_length=20000)


UPLOAD = File(default=None)


def _check(issues: list[Issue]) -> ValidateResponse:
    return ValidateResponse(issues=issues, blocked=any(issue.blocking for issue in issues))


def create_app(service_token: Optional[str], open_context: Optional[Callable] = None, max_upload_mb: int = 50,
               max_store_class: DataClass = DataClass.K2) -> FastAPI:
    """`open_context()` ist ein Kontextmanager, der einen `store.Context` liefert (Datenbanksitzung, Schlüssel, Ablage)."""
    app = FastAPI(title="swiss-procurement-evidence", version=__version__, docs_url=None, redoc_url=None)

    def authorize(authorization: str = Header(default="")) -> None:
        if not service_token:
            raise HTTPException(503, "Dienst-Token nicht konfiguriert.")
        if not hmac.compare_digest(authorization, f"Bearer {service_token}"):
            raise HTTPException(401, "Nicht berechtigt.")

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, error: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=error.status, content={"code": error.code, "message": error.message})

    @contextmanager
    def context():
        if open_context is None:
            raise HTTPException(503, "Datenbank nicht konfiguriert.")
        with open_context() as ctx:
            yield ctx

    @app.get("/v1/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "schema_version": SCHEMA_VERSION}

    @app.post("/v1/validate", response_model=ValidateResponse, dependencies=[Depends(authorize)])
    def validate(request: ValidateRequest) -> ValidateResponse:
        anchors = {anchor.anchor_id: anchor for anchor in request.anchors}
        return _check(validate_claims(request.claims, anchors, request.allowed_anchor_ids))

    router = APIRouter(prefix="/v1/projects", dependencies=[Depends(authorize)])

    @router.post("")
    def create_project(body: ProjectCreate) -> JSONResponse:
        with context() as ctx:
            project, created = store.create_project(ctx, body.external_ref, body.retain_until)
            return JSONResponse(status_code=201 if created else 200, content={
                "id": project.id, "external_ref": project.external_ref, "created": created,
                "retain_until": project.retain_until.isoformat() if project.retain_until else None,
            })

    @router.delete("/{project_id}")
    def erase_project(project_id: str, freigabe: bool = Query(default=False)) -> dict:
        with context() as ctx:
            return store.erase_project(ctx, project_id, force=freigabe)

    @router.post("/{project_id}/documents", status_code=201)
    async def import_document(project_id: str, meta: str = Form(...), file: UploadFile | None = UPLOAD) -> dict:
        try:
            parsed = DocumentMeta.model_validate_json(meta)
        except ValidationError as error:
            problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:5])
            raise Rejected(f"Ungültige Angaben (meta): {problems}", "ungueltig") from None
        limit = max_upload_mb * 1024 * 1024
        data = None
        if file is not None:
            data = await file.read(limit + 1)
            if len(data) > limit:
                raise TooLarge(f"Die Datei ist grösser als {max_upload_mb} MB.")
        request = service.ImportRequest(
            kind=parsed.kind, data_class=parsed.data_class, title=parsed.title, filename=(file.filename if file else "") or "",
            data=data, sections=[s.model_dump() for s in parsed.sections] if parsed.sections is not None else None,
            document_id=parsed.document_id, effective_at=parsed.effective_at, supersedes_version_id=parsed.supersedes_version_id,
            terms=parsed.terms, pseudonymize=parsed.pseudonymize, max_bytes=limit, max_store_class=max_store_class,
        )
        with context() as ctx:
            return service.import_document(ctx, project_id, request)

    @router.get("/{project_id}/documents")
    def documents(project_id: str) -> dict:
        with context() as ctx:
            store.get_project(ctx, project_id)
            return {"documents": docstore.list_documents(ctx, project_id)}

    @router.get("/{project_id}/anchors/{anchor_id}")
    def anchor(project_id: str, anchor_id: str) -> Anchor:
        with context() as ctx:
            store.get_project(ctx, project_id)
            return docstore.get_anchor(ctx, project_id, anchor_id)

    @router.get("/{project_id}/versions/{version_id}/anchors")
    def version_anchors(
        project_id: str, version_id: str, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
    ) -> dict:
        with context() as ctx:
            store.get_project(ctx, project_id)
            return {"anchors": [a.model_dump() for a in docstore.page_anchors(ctx, project_id, version_id, offset, limit)]}

    @router.post("/{project_id}/validate", response_model=ValidateResponse)
    def validate_in_project(project_id: str, request: ProjectValidateRequest) -> ValidateResponse:
        """Prüft gegen die gespeicherten Anker dieses Projekts. Fremde und unbekannte Anker sind «unbekannt»."""
        with context() as ctx:
            store.get_project(ctx, project_id)
            wanted = {e.anchor_id for claim in request.claims for e in claim.evidence} | set(request.allowed_anchor_ids)
            anchors = docstore.anchors_by_ids(ctx, project_id, sorted(wanted))
            return _check(validate_claims(request.claims, anchors, request.allowed_anchor_ids))

    routes_pseudo.add(router, context)
    routes_evidence.add(router, context)
    routes_tasks.add(router, context)
    app.include_router(router)
    return app
