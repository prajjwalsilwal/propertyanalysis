"""PARTIAL status when an adapter writes some but not all claimed provides."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from typing import Literal

import pytest

from deal_engine.adapters.contract import adapter_provides, missing_provides
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _PartialFakeAdapter:
    code = "partial_fake"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"block"})
    provides: Sequence[tuple[str, str]] = (("flood_sfha", "block"), ("flood_zone", "block"))
    source = SourceDef(
        code="partial_fake",
        name="Partial fake",
        tier="A",
        base_url="https://example.test",
        cadence="on_demand",
        typical_lag_days=0,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="flood_zone", name="Flood zone", unit="text", description="zone"),
        MetricDef(code="flood_sfha", name="SFHA", unit="flag", description="sfha"),
    )

    async def smoke_test(self) -> SmokeResult:
        return SmokeResult(ok=True, status="SUCCESS", detail="ok", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        today = date.today()
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="flood_zone",
            period_start=today,
            period_end=today,
            value=None,
            value_text="X",
            vintage="test",
            retrieval_url="https://example.test/nfhl",
        )


def test_missing_provides_reports_absent_codes() -> None:
    assert missing_provides(
        [("flood_sfha", "block"), ("flood_zone", "block")],
        {"flood_zone"},
    ) == ["flood_sfha"]


@pytest.mark.asyncio
async def test_partial_after_collecting_observations(sulphur_geo: GeoKeySet) -> None:
    adapter = _PartialFakeAdapter()
    provides = adapter_provides(adapter)
    assert ("flood_sfha", "block") in provides
    assert ("flood_zone", "block") in provides

    written: set[str] = set()
    rows = 0
    async for obs in adapter.fetch(sulphur_geo, None):
        written.add(obs.metric_code)
        rows += 1

    assert rows > 0
    missing = missing_provides(provides, written)
    assert missing == ["flood_sfha"]
    status = "PARTIAL" if missing else "SUCCESS"
    error = f"missing: {','.join(missing)}" if missing else None
    assert status == "PARTIAL"
    assert error == "missing: flood_sfha"
