"""Startpunkt des Dienstes: `uvicorn swiss_procurement_evidence.server:app`. Liest die Einstellungen aus der Umgebung."""
from __future__ import annotations

from contextlib import contextmanager

from . import crypto
from . import profile as profile_module
from .app import create_app
from .config import ServiceSettings, Settings
from .db import make_engine, make_sessionmaker
from .gateway import OpenAICompatGateway
from .store import Context
from .vault import Vault


def build():
    settings = ServiceSettings.from_env()
    master = crypto.load_master_key(settings.master_key_file)
    sessions = make_sessionmaker(make_engine(settings.database_url))
    vault = Vault(settings.data_dir)
    task_profile = profile_module.load()  # fehlerhafte Datei: der Dienst startet nicht, Meldung nennt die Datei
    gateway, policy, embed_model = None, None, ""
    try:
        llm = Settings.from_env()
        gateway = OpenAICompatGateway(llm.llm_url, llm.chat_model, llm.embed_model, llm.allowed_hosts, llm.api_key)
        policy, embed_model = llm.policy, llm.embed_model
    except ValueError:
        pass  # kein Modell eingerichtet: Import, Suche im Volltext und Protokolle gehen trotzdem

    @contextmanager
    def open_context():
        with sessions() as db:
            extra = {"policy": policy} if policy else {}
            yield Context(
                db=db, master_key=master, vault=vault, gateway=gateway, embed_model=embed_model, profile=task_profile, **extra
            )

    return create_app(settings.service_token, open_context, settings.max_upload_mb, settings.max_store_class)


app = build()
