from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from alembic import command
from swiss_procurement_evidence.models import Base


def test_migration_creates_exactly_the_model(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/mig.db"
    monkeypatch.setenv("SPE_DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    assert {"projects", "project_keys", "documents", "document_versions", "anchors", "audit_events"} <= set(inspect(engine).get_table_names())
    command.downgrade(config, "base")
    assert "anchors" not in inspect(create_engine(url)).get_table_names()
