"""Initial market + deal schemas with PostGIS and pg_trgm."""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from deal_engine.db.engine import SCHEMA_SQL

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(SCHEMA_SQL)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS deal CASCADE")
    op.execute("DROP SCHEMA IF EXISTS market CASCADE")
