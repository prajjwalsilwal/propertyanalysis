from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Double,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING)

geography = Table(
    "geography",
    metadata,
    Column("geo_id", BigInteger, primary_key=True, autoincrement=True),
    Column("geo_type", Text, nullable=False),
    Column("geo_code", Text, nullable=False),
    Column("name", Text),
    Column("parent_geo_id", BigInteger),
    # Geometry stored as WKT text; PostGIS column created in the Alembic migration.
    Column("geom_wkt", Text),
    UniqueConstraint("geo_type", "geo_code"),
    schema="market",
)

source = Table(
    "source",
    metadata,
    Column("source_id", Integer, primary_key=True, autoincrement=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("tier", String(1), nullable=False),
    Column("base_url", Text),
    Column("cadence", Text),
    Column("typical_lag_days", Integer),
    CheckConstraint("tier IN ('A','B','C','D')", name="tier"),
    schema="market",
)

metric = Table(
    "metric",
    metadata,
    Column("metric_id", Integer, primary_key=True, autoincrement=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("unit", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("is_derived", Boolean, nullable=False, server_default="false"),
    schema="market",
)

observation = Table(
    "observation",
    metadata,
    Column("obs_id", BigInteger, primary_key=True, autoincrement=True),
    Column("geo_id", BigInteger, nullable=False),
    Column("metric_id", Integer, nullable=False),
    Column("source_id", Integer, nullable=False),
    Column("period_start", Date, nullable=False),
    Column("period_end", Date, nullable=False),
    Column("value", Numeric),
    Column("value_text", Text),
    Column("vintage", Text),
    Column("retrieved_at", DateTime(timezone=True), nullable=False),
    Column("retrieval_url", Text, nullable=False),
    Column("quality_flag", Text),
    Column("moe", Numeric),
    Column("subject_address", Text),
    UniqueConstraint(
        "geo_id",
        "metric_id",
        "source_id",
        "period_start",
        "period_end",
        "vintage",
        name="observation_natural_key",
    ),
    schema="market",
)

adapter_run = Table(
    "adapter_run",
    metadata,
    Column("run_id", BigInteger, primary_key=True, autoincrement=True),
    Column("adapter", Text, nullable=False),
    Column("market_id", Text, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", Text, nullable=False),
    Column("rows_written", Integer, server_default="0"),
    Column("error", Text),
    schema="market",
)

snapshot = Table(
    "snapshot",
    metadata,
    Column("snapshot_id", BigInteger, primary_key=True, autoincrement=True),
    Column("market_id", Text, nullable=False),
    Column("subject_address", Text, nullable=False),
    Column("geo_key_set", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default="now()"),
    schema="market",
)

property_table = Table(
    "property",
    metadata,
    Column("property_id", BigInteger, primary_key=True, autoincrement=True),
    Column("name", Text),
    Column("address", Text, nullable=False),
    Column("lat", Double),
    Column("lon", Double),
    Column("parcel_id", Text),
    Column("geo_key_set", JSONB, nullable=False),
    Column("units", Integer),
    Column("year_built", Integer),
    Column("created_at", DateTime(timezone=True), server_default="now()"),
    schema="deal",
)

analysis_table = Table(
    "analysis",
    metadata,
    Column("analysis_id", Text, primary_key=True),
    Column("address", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default="now()"),
    schema="deal",
)

screen_table = Table(
    "screen",
    metadata,
    Column("deal_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("address", Text, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("market_snapshot_id", BigInteger),
    Column("market_snapshot_address", Text),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default="now()"),
    schema="deal",
)

parcel_facts = Table(
    "parcel_facts",
    metadata,
    Column("fact_id", BigInteger, primary_key=True, autoincrement=True),
    Column("analysis_id", Text, nullable=False),
    Column("field_code", Text, nullable=False),
    Column("value", Text, nullable=False),
    Column("source_url", Text, nullable=False),
    Column("source_name", Text, nullable=False),
    Column("retrieved_date", Date, nullable=False),
    Column("entered_by", Text, nullable=False),
    UniqueConstraint("analysis_id", "field_code", name="parcel_facts_analysis_field"),
    CheckConstraint(
        "value IS NOT NULL AND source_url IS NOT NULL AND source_name IS NOT NULL "
        "AND retrieved_date IS NOT NULL AND entered_by IS NOT NULL",
        name="parcel_facts_five_field_provenance",
    ),
    schema="deal",
)

comp_sales = Table(
    "comp_sales",
    metadata,
    Column("comp_id", BigInteger, primary_key=True, autoincrement=True),
    Column("analysis_id", Text, nullable=False),
    Column("address", Text, nullable=False),
    Column("sale_date", Date, nullable=False),
    Column("sale_price", Numeric, nullable=False),
    Column("units", Integer, nullable=False),
    Column("year_built", Integer),
    Column("price_per_unit", Numeric),
    Column("noi", Numeric),
    Column("source_url", Text, nullable=False),
    Column("source_name", Text, nullable=False),
    Column("retrieved_date", Date, nullable=False),
    Column("entered_by", Text, nullable=False),
    CheckConstraint(
        "source_url IS NOT NULL AND source_name IS NOT NULL "
        "AND retrieved_date IS NOT NULL AND entered_by IS NOT NULL",
        name="comp_sales_five_field_provenance",
    ),
    schema="deal",
)

comp_surveys = Table(
    "comp_surveys",
    metadata,
    Column("survey_id", BigInteger, primary_key=True, autoincrement=True),
    Column("analysis_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("address", Text, nullable=False),
    Column("units", Integer),
    Column("year_built", Integer),
    Column("rent_studio", Numeric),
    Column("rent_1br", Numeric),
    Column("rent_2br", Numeric),
    Column("rent_3br", Numeric),
    Column("concessions", Text),
    Column("occupancy", Numeric),
    Column("survey_date", Date, nullable=False),
    Column("source_url", Text, nullable=False),
    Column("source_name", Text, nullable=False),
    Column("retrieved_date", Date, nullable=False),
    Column("entered_by", Text, nullable=False),
    CheckConstraint(
        "source_url IS NOT NULL AND source_name IS NOT NULL "
        "AND retrieved_date IS NOT NULL AND entered_by IS NOT NULL",
        name="comp_surveys_five_field_provenance",
    ),
    schema="deal",
)


def utcnow() -> datetime:
    return datetime.now(UTC)
