"""Alembic: die Adresse kommt aus SPE_DATABASE_URL (nie aus einer Datei im Repository)."""
import os

from sqlalchemy import create_engine

from alembic import context
from swiss_procurement_evidence.models import Base

target = Base.metadata


def ignore_index(obj, name, type_, reflected, compare_to) -> bool:
    """Die Suchtabelle gibt es nur auf PostgreSQL und ist nicht im ORM-Modell (siehe index.py)."""
    return not (type_ == "table" and name == "anchor_index")


def _url() -> str:
    url = context.get_x_argument(as_dictionary=True).get("url") or os.environ.get("SPE_DATABASE_URL", "")
    if not url:
        raise SystemExit("SPE_DATABASE_URL ist nicht gesetzt.")
    return url


def run() -> None:
    if context.is_offline_mode():
        context.configure(url=_url(), target_metadata=target, literal_binds=True, include_object=ignore_index)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target, include_object=ignore_index)
        with context.begin_transaction():
            context.run_migrations()


run()
