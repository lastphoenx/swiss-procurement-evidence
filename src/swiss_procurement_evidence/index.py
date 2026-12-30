"""Index für die Suche (nur PostgreSQL mit pgvector): Wortstämme (deutsch) und Vektoren je Anker.

Der Klartext der Anker bleibt verschlüsselt. Der Index enthält abgeleitete Daten (Wortstämme, Vektoren) im Klartext und wird
beim Löschen des Projekts vollständig entfernt (Option A des Konzepts). Die Tabelle ist bewusst nicht im ORM-Modell:
sie gibt es nur auf PostgreSQL.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import docstore
from .embedding import EMBED_CONFIG_VERSION, EMBED_DIMS, embed_documents
from .errors import Forbidden, ServiceError
from .policy import PolicyError
from .schemas import DataClass
from .store import Context, audit, get_project

TABLE = "anchor_index"
BATCH = 16

SCHEMA = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        anchor_id varchar(80) PRIMARY KEY,
        project_id varchar(32) NOT NULL,
        version_id varchar(40) NOT NULL,
        tsv tsvector NOT NULL,
        embedding vector({EMBED_DIMS}),
        config varchar(120) NOT NULL DEFAULT ''
    )""",
    f"CREATE INDEX IF NOT EXISTS ix_{TABLE}_project ON {TABLE} (project_id, version_id)",
    f"CREATE INDEX IF NOT EXISTS ix_{TABLE}_tsv ON {TABLE} USING gin (tsv)",
)


class NoIndex(ServiceError):
    status, code = 501, "kein_index"


class NoModel(ServiceError):
    status, code = 503, "kein_modell"


def create_schema(engine: Engine) -> None:
    with engine.begin() as connection:
        for statement in SCHEMA:
            connection.execute(text(statement))


def drop_schema(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))


def available(ctx: Context) -> bool:
    if ctx.db.get_bind().dialect.name != "postgresql":
        return False
    return bool(ctx.db.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": TABLE}).scalar())


def require(ctx: Context) -> None:
    if not available(ctx):
        raise NoIndex("Die Suche braucht PostgreSQL mit der Erweiterung pgvector und die aktuelle Datenbankwanderung.")


def config_id(ctx: Context) -> str:
    return f"{ctx.embed_model}|{EMBED_DIMS}|{EMBED_CONFIG_VERSION}"


def vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.7g}" for value in vector) + "]"


def index_version(ctx: Context, project_id: str, version_id: str) -> dict:
    """Wortstämme und Vektoren aller Anker einer Version neu aufbauen. Prüft zuerst die Datenklasse."""
    project = get_project(ctx, project_id)
    require(ctx)
    version, document = docstore.version_with_document(ctx, project_id, version_id)
    if ctx.gateway is None or not ctx.embed_model:
        raise NoModel("Es ist kein Embedding-Modell eingerichtet.")
    try:
        ctx.policy.ensure_allowed(DataClass(document.data_class))
    except PolicyError as error:
        audit(ctx, project.external_ref, "index abgelehnt", "version", version_id, {"grund": "datenklasse"})
        ctx.db.commit()
        raise Forbidden(str(error), "datenklasse") from None
    rows = list(docstore.iter_texts(ctx, project_id, version_id))
    config = config_id(ctx)
    ctx.db.execute(text(f"DELETE FROM {TABLE} WHERE project_id = :p AND version_id = :v"), {"p": project_id, "v": version_id})
    for start in range(0, len(rows), BATCH):
        part = rows[start:start + BATCH]
        vectors = embed_documents(ctx.gateway, [body for _, body in part])
        for (anchor_id, body), vector in zip(part, vectors, strict=True):
            ctx.db.execute(
                text(
                    f"INSERT INTO {TABLE} (anchor_id, project_id, version_id, tsv, embedding, config) "
                    "VALUES (:a, :p, :v, to_tsvector('german', :t), CAST(:e AS vector), :c)"
                ),
                {"a": anchor_id, "p": project_id, "v": version_id, "t": body, "e": vector_literal(vector), "c": config},
            )
    audit(ctx, project.external_ref, "index aufgebaut", "version", version_id, {"anker": len(rows), "stand": config})
    ctx.db.commit()
    return {"version_id": version.id, "indexed": len(rows), "total": version.anchor_count, "config": config}


def status(ctx: Context, project_id: str, version_id: str) -> dict:
    get_project(ctx, project_id)
    version, _ = docstore.version_with_document(ctx, project_id, version_id)
    if not available(ctx):
        return {"version_id": version.id, "available": False, "indexed": 0, "total": version.anchor_count, "current": False}
    row = ctx.db.execute(
        text(f"SELECT count(*), count(*) FILTER (WHERE config = :c) FROM {TABLE} WHERE project_id = :p AND version_id = :v"),
        {"p": project_id, "v": version_id, "c": config_id(ctx)},
    ).one()
    return {
        "version_id": version.id, "available": True, "indexed": row[0], "total": version.anchor_count,
        "current": row[1] == version.anchor_count and row[0] == row[1],
    }


def delete_project(ctx: Context, project_id: str) -> int:
    """Beim Löschen eines Projekts: alle Indexzeilen entfernen. Ohne Indextabelle gibt es nichts zu löschen."""
    if not available(ctx):
        return 0
    return ctx.db.execute(text(f"DELETE FROM {TABLE} WHERE project_id = :p"), {"p": project_id}).rowcount or 0


