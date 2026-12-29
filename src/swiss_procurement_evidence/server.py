"""Startpunkt des Dienstes: `uvicorn swiss_procurement_evidence.server:app`. Liest die Einstellungen aus der Umgebung."""
from __future__ import annotations

from contextlib import contextmanager

from . import crypto
from .app import create_app
from .config import ServiceSettings
from .db import make_engine, make_sessionmaker
from .store import Context
from .vault import Vault


def build():
    settings = ServiceSettings.from_env()
    master = crypto.load_master_key(settings.master_key_file)
    sessions = make_sessionmaker(make_engine(settings.database_url))
    vault = Vault(settings.data_dir)

    @contextmanager
    def open_context():
        with sessions() as db:
            yield Context(db=db, master_key=master, vault=vault)

    return create_app(settings.service_token, open_context, settings.max_upload_mb, settings.max_store_class)


app = build()
