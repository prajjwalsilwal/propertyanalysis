from __future__ import annotations

from datetime import datetime
from urllib.parse import urlparse

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine
from tests.fakes import FakeAdapter

from deal_engine.constants import BUILD_EPOCH
from deal_engine.db.tables import adapter_run, metric, observation, source
from deal_engine.db.writer import (
    finish_adapter_run,
    register_catalog,
    start_adapter_run,
    write_observations,
)
from deal_engine.features.definitions import DERIVED_METRICS
from deal_engine.types import GeoKeySet


@pytest.mark.db
@pytest.mark.asyncio
async def test_inv1_observation_provenance_not_null(
    db_engine: AsyncEngine, sulphur_geo: GeoKeySet
) -> None:
    adapter = FakeAdapter()
    async with db_engine.begin() as conn:
        source_ids, metric_ids = await register_catalog(conn, [adapter.source], list(adapter.metrics))
        await write_observations(
            conn,
            adapter.fetch(sulphur_geo, None),
            source_id=source_ids[adapter.code],
            metric_ids=metric_ids,
        )
        result = await conn.execute(
            select(observation.c.retrieval_url, observation.c.retrieved_at)
        )
        rows = result.all()
    assert rows
    for url, retrieved_at in rows:
        assert url
        assert retrieved_at is not None


@pytest.mark.db
@pytest.mark.asyncio
async def test_inv2_retrieval_host_matches_source(
    db_engine: AsyncEngine, sulphur_geo: GeoKeySet
) -> None:
    adapter = FakeAdapter()
    async with db_engine.begin() as conn:
        source_ids, metric_ids = await register_catalog(conn, [adapter.source], list(adapter.metrics))
        await write_observations(
            conn,
            adapter.fetch(sulphur_geo, None),
            source_id=source_ids[adapter.code],
            metric_ids=metric_ids,
        )
        result = await conn.execute(
            select(observation.c.retrieval_url, source.c.base_url).join(
                source, observation.c.source_id == source.c.source_id
            )
        )
        for retrieval_url, base_url in result.all():
            obs_host = (urlparse(str(retrieval_url)).hostname or "").lower()
            src_host = (urlparse(str(base_url)).hostname or "").lower()
            assert obs_host == src_host


@pytest.mark.db
@pytest.mark.asyncio
async def test_inv3_retrieved_at_bounds(db_engine: AsyncEngine, sulphur_geo: GeoKeySet) -> None:
    adapter = FakeAdapter()
    async with db_engine.begin() as conn:
        source_ids, metric_ids = await register_catalog(conn, [adapter.source], list(adapter.metrics))
        await write_observations(
            conn,
            adapter.fetch(sulphur_geo, None),
            source_id=source_ids[adapter.code],
            metric_ids=metric_ids,
        )
        result = await conn.execute(select(observation.c.retrieved_at))
        now = datetime.now(tz=BUILD_EPOCH.tzinfo)
        for (retrieved_at,) in result.all():
            assert retrieved_at >= BUILD_EPOCH
            assert retrieved_at <= now


@pytest.mark.db
@pytest.mark.asyncio
async def test_inv4_metrics_were_declared(db_engine: AsyncEngine, sulphur_geo: GeoKeySet) -> None:
    adapter = FakeAdapter()
    declared = {m.code for m in adapter.metrics} | {m.code for m in DERIVED_METRICS}
    async with db_engine.begin() as conn:
        source_ids, metric_ids = await register_catalog(
            conn, [adapter.source], list(adapter.metrics) + list(DERIVED_METRICS)
        )
        await write_observations(
            conn,
            adapter.fetch(sulphur_geo, None),
            source_id=source_ids[adapter.code],
            metric_ids=metric_ids,
        )
        result = await conn.execute(
            select(metric.c.code).select_from(
                observation.join(metric, observation.c.metric_id == metric.c.metric_id)
            )
        )
        for (code,) in result.all():
            assert code in declared


@pytest.mark.db
@pytest.mark.asyncio
async def test_inv5_rerun_row_count_identical(db_engine: AsyncEngine, sulphur_geo: GeoKeySet) -> None:
    adapter = FakeAdapter()
    async with db_engine.begin() as conn:
        source_ids, metric_ids = await register_catalog(conn, [adapter.source], list(adapter.metrics))
        first = await write_observations(
            conn,
            adapter.fetch(sulphur_geo, None),
            source_id=source_ids[adapter.code],
            metric_ids=metric_ids,
        )
        second = await write_observations(
            conn,
            adapter.fetch(sulphur_geo, None),
            source_id=source_ids[adapter.code],
            metric_ids=metric_ids,
        )
        from deal_engine.db.writer import count_observations

        total = await count_observations(conn)
    assert first[0] == second[0]
    assert total == first[0]


@pytest.mark.db
@pytest.mark.asyncio
async def test_inv9_success_requires_rows(db_engine: AsyncEngine) -> None:
    async with db_engine.begin() as conn:
        run_id = await start_adapter_run(conn, "fake_source", "sulphur_la")
        await finish_adapter_run(conn, run_id, status="SUCCESS", rows_written=1)
        bad = await start_adapter_run(conn, "empty_source", "sulphur_la")
        await finish_adapter_run(conn, bad, status="BLOCKED_EXTERNAL", rows_written=0)
        result = await conn.execute(
            select(adapter_run.c.status, adapter_run.c.rows_written)
        )
        for status, rows_written in result.all():
            if status == "SUCCESS":
                assert int(rows_written) >= 1
