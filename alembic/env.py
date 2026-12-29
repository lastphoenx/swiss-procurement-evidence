"""Alembic: die Adresse kommt aus SPE_DATABASE_URL (nie aus einer Datei im Repository)."""
import os

from sqlalchemy import create_engine

from alembic import context
from swiss_procurement_evidence.models import Base

target = Base.metadata


def _url() -> str:
    url = context.get_x_argument(as_dictionary=True).get("url") or os.environ.get("SPE_DATABASE_URL", "")
    if not url:
        raise SystemExit("SPE_DATABASE_URL ist nicht gesetzt.")
    return url


def run() -> None:
    if context.is_offline_mode():
        context.configure(url=_url(), target_metadata=target, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target)
        with context.begin_transaction():
            context.run_migrations()


run()
