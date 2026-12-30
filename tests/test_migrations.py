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


def test_postgres_migration_creates_the_search_index():
    import os

    import pytest
    from sqlalchemy import text

    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("braucht TEST_DATABASE_URL auf PostgreSQL mit pgvector")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    os.environ["SPE_DATABASE_URL"] = url
    config = Config("alembic.ini")
    try:
        command.upgrade(config, "head")
        assert "anchor_index" in inspect(engine).get_table_names()
        with engine.connect() as connection:
            skip_index = lambda o, n, t, r, c: not (t == "table" and n == "anchor_index")  # noqa: E731
            context = MigrationContext.configure(connection, opts={"include_object": skip_index})
            assert compare_metadata(context, Base.metadata) == []
        command.downgrade(config, "0001")
        assert "anchor_index" not in inspect(engine).get_table_names()
    finally:
        os.environ.pop("SPE_DATABASE_URL", None)
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        engine.dispose()
