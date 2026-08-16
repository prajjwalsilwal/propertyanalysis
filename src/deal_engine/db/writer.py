"""SQLAlchemy Core writer. Upserts on the observation natural key. No ORM models."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from deal_engine.db.tables import (
    adapter_run,
    geography,
    metric,
    observation,
    snapshot,
    source,
    utcnow,
)
from deal_engine.types import GeoKeySet, MetricDef, Observation, SourceDef


async def upsert_source(conn: AsyncConnection, spec: SourceDef) -> int:
    stmt = (
        insert(source)
        .values(
            code=spec.code,
            name=spec.name,
            tier=spec.tier,
            base_url=spec.base_url,
            cadence=spec.cadence,
            typical_lag_days=spec.typical_lag_days,
        )
        .on_conflict_do_update(
            index_elements=[source.c.code],
            set_={
                "name": spec.name,
                "tier": spec.tier,
                "base_url": spec.base_url,
                "cadence": spec.cadence,
                "typical_lag_days": spec.typical_lag_days,
            },
        )
        .returning(source.c.source_id)
    )
    result = await conn.execute(stmt)
    source_id = result.scalar_one()
    return int(source_id)


async def upsert_metric(conn: AsyncConnection, spec: MetricDef) -> int:
    stmt = (
        insert(metric)
        .values(
            code=spec.code,
            name=spec.name,
            unit=spec.unit,
            description=spec.description,
            is_derived=spec.is_derived,
        )
        .on_conflict_do_update(
            index_elements=[metric.c.code],
            set_={
                "name": spec.name,
                "unit": spec.unit,
                "description": spec.description,
                "is_derived": spec.is_derived,
            },
        )
        .returning(metric.c.metric_id)
    )
    result = await conn.execute(stmt)
    return int(result.scalar_one())


async def upsert_geography(
    conn: AsyncConnection,
    geo_type: str,
    geo_code: str,
    *,
    name: str | None = None,
    parent_geo_id: int | None = None,
) -> int:
    stmt = (
        insert(geography)
        .values(
            geo_type=geo_type,
            geo_code=geo_code,
            name=name,
            parent_geo_id=parent_geo_id,
        )
        .on_conflict_do_update(
            index_elements=[geography.c.geo_type, geography.c.geo_code],
            set_={"name": func.coalesce(name, geography.c.name)},
        )
        .returning(geography.c.geo_id)
    )
    result = await conn.execute(stmt)
    return int(result.scalar_one())


async def persist_geo_key_set(conn: AsyncConnection, geo: GeoKeySet) -> dict[str, int]:
    ids: dict[str, int] = {}
    parent: int | None = None
    for geo_type, geo_code, name in geo.pairs():
        geo_id = await upsert_geography(conn, geo_type, geo_code, name=name, parent_geo_id=parent)
        ids[geo_type] = geo_id
        if geo_type in {"state", "county"}:
            parent = geo_id
    return ids


async def write_observations(
    conn: AsyncConnection,
    rows: AsyncIterator[Observation] | Sequence[Observation],
    *,
    source_id: int,
    metric_ids: dict[str, int],
    retrieved_at: datetime | None = None,
) -> tuple[int, set[str]]:
    ts = retrieved_at or utcnow()
    written = 0
    metric_codes: set[str] = set()
    if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes)):
        for obs in rows:
            await _write_one(conn, obs, source_id=source_id, metric_ids=metric_ids, ts=ts)
            written += 1
            metric_codes.add(obs.metric_code)
        return written, metric_codes
    async for obs in rows:
        await _write_one(conn, obs, source_id=source_id, metric_ids=metric_ids, ts=ts)
        written += 1
        metric_codes.add(obs.metric_code)
    return written, metric_codes


async def _write_one(
    conn: AsyncConnection,
    obs: Observation,
    *,
    source_id: int,
    metric_ids: dict[str, int],
    ts: datetime,
) -> None:
    if obs.metric_code not in metric_ids:
        msg = f"undeclared metric code at write time: {obs.metric_code}"
        raise ValueError(msg)
    geo_id = await upsert_geography(conn, obs.geo_type, obs.geo_code, name=obs.geo_name)
    stmt = (
        insert(observation)
        .values(
            geo_id=geo_id,
            metric_id=metric_ids[obs.metric_code],
            source_id=source_id,
            period_start=obs.period_start,
            period_end=obs.period_end,
            value=obs.value,
            value_text=obs.value_text,
            vintage=obs.vintage,
            retrieved_at=ts,
            retrieval_url=obs.retrieval_url,
            quality_flag=obs.quality_flag,
            moe=obs.moe,
            subject_address=obs.subject_address,
        )
        .on_conflict_do_update(
            index_elements=[
                observation.c.geo_id,
                observation.c.metric_id,
                observation.c.source_id,
                observation.c.period_start,
                observation.c.period_end,
                observation.c.vintage,
            ],
            set_={
                "value": obs.value,
                "value_text": obs.value_text,
                "retrieved_at": ts,
                "retrieval_url": obs.retrieval_url,
                "quality_flag": obs.quality_flag,
                "moe": obs.moe,
                "subject_address": obs.subject_address,
            },
        )
    )
    await conn.execute(stmt)


async def persist_snapshot(conn: AsyncConnection, market_id: str, geo: GeoKeySet) -> int:
    stmt = (
        insert(snapshot)
        .values(
            market_id=market_id,
            subject_address=geo.address,
            geo_key_set=geo.model_dump(mode="json"),
            created_at=utcnow(),
        )
        .returning(snapshot.c.snapshot_id)
    )
    result = await conn.execute(stmt)
    return int(result.scalar_one())


async def latest_snapshot_address(conn: AsyncConnection, market_id: str) -> str | None:
    stmt = (
        select(snapshot.c.subject_address)
        .where(snapshot.c.market_id == market_id)
        .order_by(snapshot.c.snapshot_id.desc())
        .limit(1)
    )
    result = await conn.execute(stmt)
    value = result.scalar_one_or_none()
    return str(value) if value is not None else None


async def start_adapter_run(conn: AsyncConnection, adapter: str, market_id: str) -> int:
    stmt = (
        insert(adapter_run)
        .values(
            adapter=adapter,
            market_id=market_id,
            started_at=utcnow(),
            status="RUNNING",
        )
        .returning(adapter_run.c.run_id)
    )
    result = await conn.execute(stmt)
    return int(result.scalar_one())


async def finish_adapter_run(
    conn: AsyncConnection,
    run_id: int,
    *,
    status: str,
    rows_written: int,
    error: str | None = None,
) -> None:
    stmt = (
        adapter_run.update()
        .where(adapter_run.c.run_id == run_id)
        .values(
            finished_at=utcnow(),
            status=status,
            rows_written=rows_written,
            error=error,
        )
    )
    await conn.execute(stmt)


async def count_observations(conn: AsyncConnection) -> int:
    result = await conn.execute(select(func.count()).select_from(observation))
    return int(result.scalar_one())


def host_of(url: str) -> str:
    parsed = urlparse(url)
    return (parsed.hostname or "").lower()


async def register_catalog(
    conn: AsyncConnection,
    sources: Sequence[SourceDef],
    metrics: Sequence[MetricDef],
) -> tuple[dict[str, int], dict[str, int]]:
    source_ids: dict[str, int] = {}
    metric_ids: dict[str, int] = {}
    for source_spec in sources:
        source_ids[source_spec.code] = await upsert_source(conn, source_spec)
    for metric_spec in metrics:
        metric_ids[metric_spec.code] = await upsert_metric(conn, metric_spec)
    return source_ids, metric_ids


async def ping(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        await conn.exec_driver_sql("SELECT 1")
