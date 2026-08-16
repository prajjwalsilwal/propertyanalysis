from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from tests.fakes import FakeAdapter

from deal_engine.db.writer import (
    count_observations,
    register_catalog,
    write_observations,
)
from deal_engine.types import GeoKeySet


@pytest.mark.db
@pytest.mark.asyncio
async def test_writer_upsert_is_idempotent(db_engine: AsyncEngine, sulphur_geo: GeoKeySet) -> None:
    adapter = FakeAdapter(Decimal("42"))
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
        total = await count_observations(conn)
    assert first[0] == 1
    assert second[0] == 1
    assert first[1] == {"fake_pop"}
    assert total == 1


@pytest.mark.db
@pytest.mark.asyncio
async def test_writer_rejects_undeclared_metric(db_engine: AsyncEngine, sulphur_geo: GeoKeySet) -> None:
    from deal_engine.types import Observation

    adapter = FakeAdapter()
    rogue = Observation(
        geo_type="county",
        geo_code=sulphur_geo.county,
        metric_code="not_declared",
        period_start=date(2023, 1, 1),
        period_end=date(2023, 12, 31),
        value=Decimal("1"),
        vintage="v1",
        retrieval_url="https://example.test/data/pop",
    )
    async with db_engine.begin() as conn:
        source_ids, metric_ids = await register_catalog(conn, [adapter.source], list(adapter.metrics))
        with pytest.raises(ValueError, match="undeclared metric"):

            async def _one() -> None:
                await write_observations(
                    conn,
                    [rogue],
                    source_id=source_ids[adapter.code],
                    metric_ids=metric_ids,
                )

            await _one()
