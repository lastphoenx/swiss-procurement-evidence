"""REST-API v1 (zustandslos in M0). Aufgerufen nur von pm-hub, mit Dienst-Token."""
from __future__ import annotations

import hmac
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import Field

from . import __version__
from .schemas import SCHEMA_VERSION, Anchor, Claim, Issue, Strict
from .validator import validate_claims


class ValidateRequest(Strict):
    claims: list[Claim] = Field(max_length=200)
    anchors: list[Anchor] = Field(max_length=2000)
    allowed_anchor_ids: list[str]


class ValidateResponse(Strict):
    issues: list[Issue]
    blocked: bool


def create_app(service_token: Optional[str]) -> FastAPI:
    app = FastAPI(title="swiss-procurement-evidence", version=__version__, docs_url=None, redoc_url=None)

    def authorize(authorization: str = Header(default="")) -> None:
        if not service_token:
            raise HTTPException(503, "Dienst-Token nicht konfiguriert.")
        if not hmac.compare_digest(authorization, f"Bearer {service_token}"):
            raise HTTPException(401, "Nicht berechtigt.")

    @app.get("/v1/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "schema_version": SCHEMA_VERSION}

    @app.post("/v1/validate", response_model=ValidateResponse, dependencies=[Depends(authorize)])
    def validate(request: ValidateRequest) -> ValidateResponse:
        anchors = {anchor.anchor_id: anchor for anchor in request.anchors}
        issues = validate_claims(request.claims, anchors, request.allowed_anchor_ids)
        return ValidateResponse(issues=issues, blocked=any(issue.blocking for issue in issues))

    return app
