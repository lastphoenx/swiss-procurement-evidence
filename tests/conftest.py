import os
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from swiss_procurement_evidence import crypto
from swiss_procurement_evidence.app import create_app
from swiss_procurement_evidence.db import make_engine, make_sessionmaker
from swiss_procurement_evidence.models import Base, ProjectKey
from swiss_procurement_evidence.store import Context
from swiss_procurement_evidence.vault import Vault

TOKEN = "test-token-erfunden"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def env(tmp_path):
    """Datenbank (SQLite oder TEST_DATABASE_URL), Hauptschlüssel, Ablage; alles frisch je Test."""
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path}/test.db"
    engine = make_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    sessions = make_sessionmaker(engine)
    master, vault = crypto.generate_key(), Vault(tmp_path / "data")

    @contextmanager
    def open_context():
        with sessions() as db:
            yield Context(db=db, master_key=master, vault=vault)

    yield {"open": open_context, "sessions": sessions, "vault": vault, "master": master, "tmp": tmp_path}
    engine.dispose()


@pytest.fixture
def client(env):
    return TestClient(create_app(TOKEN, env["open"], max_upload_mb=2))


@pytest.fixture
def project(client):
    return client.post("/v1/projects", json={"external_ref": "PRJ-1"}, headers=HEADERS).json()["id"]


def upload(client, project_id, data=None, filename="x.bin", **meta):
    import json

    meta = {"kind": "pflichtenheft", "data_class": "K0", "title": "Testdokument", **meta}
    files = {"file": (filename, data)} if data is not None else None
    return client.post(f"/v1/projects/{project_id}/documents", data={"meta": json.dumps(meta)}, files=files, headers=HEADERS)


def raw_rows(env, model):
    with env["sessions"]() as db:
        return db.scalars(select(model)).all()


def key_rows(env):
    return raw_rows(env, ProjectKey)
