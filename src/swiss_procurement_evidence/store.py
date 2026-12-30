"""Projekte, Schlüssel, Löschen, Audit. Jede Abfrage kennt die Projektkennung."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import crypto
from .errors import Conflict, Gone, NotFound
from .gateway import ModelGateway
from .models import Anchor, AuditEvent, Document, DocumentVersion, Project, ProjectKey
from .policy import Policy
from .profile import Profile
from .vault import Vault


@dataclass
class Context:
    db: Session
    master_key: bytes
    vault: Vault
    gateway: ModelGateway | None = None  # fehlt, wenn kein Modell eingerichtet ist: Volltext geht, Vektoren nicht
    policy: Policy = field(default_factory=Policy)
    embed_model: str = ""
    profile: Profile = field(default_factory=Profile)


def audit(ctx: Context, project_ref: str, action: str, object_type: str, object_id: str, detail: dict | None = None) -> None:
    """Aktionstext höchstens 40 Zeichen; `detail` nur Zahlen und Kennungen, nie Inhalt."""
    ctx.db.add(
        AuditEvent(project_ref=project_ref, action=action[:40], object_type=object_type, object_id=object_id, detail=detail or {})
    )


def create_project(ctx: Context, external_ref: str, retain_until: date | None = None) -> tuple[Project, bool]:
    """Legt ein Projekt an (idempotent über `external_ref`). Gibt (Projekt, neu angelegt) zurück."""
    existing = ctx.db.scalar(select(Project).where(Project.external_ref == external_ref))
    if existing is not None:
        if existing.status != "aktiv":
            raise Gone("Das Projekt wurde gelöscht; die Referenz kann nicht erneut verwendet werden.")
        return existing, False
    project = Project(id=uuid.uuid4().hex[:16], external_ref=external_ref, retain_until=retain_until)
    ctx.db.add(project)
    ctx.db.flush()
    dek = crypto.generate_key()
    ctx.db.add(ProjectKey(project_id=project.id, wrapped_dek=crypto.encrypt(ctx.master_key, dek, f"dek:{project.id}")))
    audit(ctx, external_ref, "projekt angelegt", "projekt", project.id)
    ctx.db.commit()
    return project, True


def get_project(ctx: Context, project_id: str) -> Project:
    project = ctx.db.get(Project, project_id)
    if project is None:
        raise NotFound("Projekt nicht gefunden.")
    if project.status != "aktiv":
        raise Gone("Das Projekt wurde gelöscht.")
    return project


def project_key(ctx: Context, project_id: str) -> bytes:
    row = ctx.db.get(ProjectKey, project_id)
    if row is None:
        raise Gone("Der Projektschlüssel existiert nicht mehr; die Inhalte sind unlesbar.")
    return crypto.decrypt(ctx.master_key, row.wrapped_dek, f"dek:{project_id}")


def erase_project(ctx: Context, project_id: str, force: bool = False) -> dict:
    """Löscht Schlüssel, Dateien und Inhalte. Das Audit bleibt. Vor `retain_until` nur mit `force`."""
    project = ctx.db.get(Project, project_id)
    if project is None:
        raise NotFound("Projekt nicht gefunden.")
    if project.status != "aktiv":
        return {"status": "geloescht", "bereits": True}
    if project.retain_until and project.retain_until > datetime.now(timezone.utc).date() and not force:
        raise Conflict(
            f"Aufbewahrung bis {project.retain_until.isoformat()}; Löschen nur mit ausdrücklicher Freigabe.", "aufbewahrung"
        )
    from . import index  # hier erst, weil index selbst store importiert

    anchors = select(func.count()).select_from(Anchor).where(Anchor.project_id == project_id)
    counts = {"index": index.delete_project(ctx, project_id), "anker": ctx.db.scalar(anchors) or 0}
    ctx.db.execute(delete(Anchor).where(Anchor.project_id == project_id))
    ctx.db.execute(delete(DocumentVersion).where(DocumentVersion.project_id == project_id))
    ctx.db.execute(delete(Document).where(Document.project_id == project_id))
    ctx.db.execute(delete(ProjectKey).where(ProjectKey.project_id == project_id))
    counts["dateien"] = ctx.vault.erase_project(project_id)
    project.status, project.erased_at = "geloescht", datetime.now(timezone.utc)
    audit(ctx, project.external_ref, "projekt geloescht", "projekt", project_id, {**counts, "freigabe": bool(force)})
    ctx.db.commit()
    return {"status": "geloescht", "bereits": False, **counts}
