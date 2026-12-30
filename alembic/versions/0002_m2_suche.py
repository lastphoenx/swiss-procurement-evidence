"""M2a: Suchindex (nur PostgreSQL mit pgvector)

Revision ID: 0002
Revises: 0001
"""
from alembic import op
from swiss_procurement_evidence import index

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return  # SQLite (Tests): kein Index, Suche meldet «kein_index»
    for statement in index.SCHEMA:
        op.execute(statement)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"DROP TABLE IF EXISTS {index.TABLE}")
