"""Manual parcel facts and comps with five-field provenance."""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_parcel_facts"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS deal.parcel_facts (
  fact_id BIGSERIAL PRIMARY KEY,
  analysis_id TEXT NOT NULL,
  field_code TEXT NOT NULL,
  value TEXT NOT NULL,
  source_url TEXT NOT NULL,
  source_name TEXT NOT NULL,
  retrieved_date DATE NOT NULL,
  entered_by TEXT NOT NULL,
  UNIQUE (analysis_id, field_code),
  CONSTRAINT parcel_facts_five_field_provenance CHECK (
    value IS NOT NULL AND source_url IS NOT NULL AND source_name IS NOT NULL
    AND retrieved_date IS NOT NULL AND entered_by IS NOT NULL
  )
);

CREATE TABLE IF NOT EXISTS deal.comp_sales (
  comp_id BIGSERIAL PRIMARY KEY,
  analysis_id TEXT NOT NULL,
  address TEXT NOT NULL,
  sale_date DATE NOT NULL,
  sale_price NUMERIC NOT NULL,
  units INT NOT NULL,
  year_built INT,
  price_per_unit NUMERIC,
  noi NUMERIC,
  source_url TEXT NOT NULL,
  source_name TEXT NOT NULL,
  retrieved_date DATE NOT NULL,
  entered_by TEXT NOT NULL,
  CONSTRAINT comp_sales_five_field_provenance CHECK (
    source_url IS NOT NULL AND source_name IS NOT NULL
    AND retrieved_date IS NOT NULL AND entered_by IS NOT NULL
  )
);
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS deal.comp_sales")
    op.execute("DROP TABLE IF EXISTS deal.parcel_facts")
