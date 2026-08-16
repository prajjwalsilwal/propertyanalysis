"""Manual rent-comp surveys with five-field provenance."""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003_comp_surveys"
down_revision: str | Sequence[str] | None = "0002_parcel_facts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS deal.comp_surveys (
  survey_id BIGSERIAL PRIMARY KEY,
  analysis_id TEXT NOT NULL,
  name TEXT NOT NULL,
  address TEXT NOT NULL,
  units INT,
  year_built INT,
  rent_studio NUMERIC,
  rent_1br NUMERIC,
  rent_2br NUMERIC,
  rent_3br NUMERIC,
  concessions TEXT,
  occupancy NUMERIC,
  survey_date DATE NOT NULL,
  source_url TEXT NOT NULL,
  source_name TEXT NOT NULL,
  retrieved_date DATE NOT NULL,
  entered_by TEXT NOT NULL,
  CONSTRAINT comp_surveys_five_field_provenance CHECK (
    source_url IS NOT NULL AND source_name IS NOT NULL
    AND retrieved_date IS NOT NULL AND entered_by IS NOT NULL
  )
);
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS deal.comp_surveys")
