from __future__ import annotations

import asyncio
import sys

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from deal_engine.settings import Settings, get_settings

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE SCHEMA IF NOT EXISTS market;
CREATE SCHEMA IF NOT EXISTS deal;

CREATE TABLE IF NOT EXISTS market.geography (
  geo_id        BIGSERIAL PRIMARY KEY,
  geo_type      TEXT NOT NULL,
  geo_code      TEXT NOT NULL,
  name          TEXT,
  parent_geo_id BIGINT REFERENCES market.geography(geo_id),
  geom          GEOMETRY(MULTIPOLYGON, 4326),
  geom_wkt      TEXT,
  UNIQUE (geo_type, geo_code)
);

CREATE TABLE IF NOT EXISTS market.source (
  source_id SERIAL PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  tier CHAR(1) NOT NULL CHECK (tier IN ('A','B','C','D')),
  base_url TEXT,
  cadence TEXT,
  typical_lag_days INT
);

CREATE TABLE IF NOT EXISTS market.metric (
  metric_id SERIAL PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  unit TEXT NOT NULL,
  description TEXT NOT NULL,
  is_derived BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS market.observation (
  obs_id        BIGSERIAL PRIMARY KEY,
  geo_id        BIGINT NOT NULL REFERENCES market.geography(geo_id),
  metric_id     INT    NOT NULL REFERENCES market.metric(metric_id),
  source_id     INT    NOT NULL REFERENCES market.source(source_id),
  period_start  DATE NOT NULL,
  period_end    DATE NOT NULL,
  value         NUMERIC,
  value_text    TEXT,
  vintage       TEXT,
  retrieved_at  TIMESTAMPTZ NOT NULL,
  retrieval_url TEXT NOT NULL,
  quality_flag  TEXT,
  moe           NUMERIC,
  subject_address TEXT,
  CONSTRAINT observation_natural_key UNIQUE (geo_id, metric_id, source_id, period_start, period_end, vintage)
);
CREATE INDEX IF NOT EXISTS ix_observation_metric_geo_period
  ON market.observation (metric_id, geo_id, period_start DESC);

CREATE TABLE IF NOT EXISTS market.adapter_run (
  run_id BIGSERIAL PRIMARY KEY,
  adapter TEXT NOT NULL,
  market_id TEXT NOT NULL,
  started_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ,
  status TEXT NOT NULL,
  rows_written INT DEFAULT 0,
  error TEXT
);

CREATE TABLE IF NOT EXISTS market.snapshot (
  snapshot_id BIGSERIAL PRIMARY KEY,
  market_id TEXT NOT NULL,
  subject_address TEXT NOT NULL,
  geo_key_set JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE market.observation ADD COLUMN IF NOT EXISTS subject_address TEXT;

CREATE TABLE IF NOT EXISTS deal.property (
  property_id BIGSERIAL PRIMARY KEY,
  name TEXT,
  address TEXT NOT NULL,
  lat DOUBLE PRECISION,
  lon DOUBLE PRECISION,
  parcel_id TEXT,
  geo_key_set JSONB NOT NULL,
  units INT,
  year_built INT,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS deal.analysis (
  analysis_id TEXT PRIMARY KEY,
  address TEXT NOT NULL,
  status TEXT NOT NULL,
  payload JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS deal.screen (
  deal_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  address TEXT NOT NULL,
  payload JSONB NOT NULL,
  market_snapshot_id BIGINT REFERENCES market.snapshot(snapshot_id),
  market_snapshot_address TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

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


def make_engine(url: str | None = None, *, settings: Settings | None = None) -> AsyncEngine:
    resolved = url or (settings or get_settings()).database_url
    return create_async_engine(resolved, pool_pre_ping=True)


async def apply_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.exec_driver_sql(SCHEMA_SQL)


async def reset_analytics_store(conn: AsyncConnection) -> None:
    await conn.exec_driver_sql(
        "TRUNCATE market.observation, market.adapter_run, market.snapshot, deal.screen, deal.property, deal.analysis, "
        "deal.parcel_facts, deal.comp_sales, deal.comp_surveys, "
        "market.geography, market.metric, market.source RESTART IDENTITY CASCADE"
    )
