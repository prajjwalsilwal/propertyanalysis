from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from typing import ClassVar, Literal

from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class FakeAdapter:
    code = "fake_source"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="fake_source",
        name="Fake Source",
        tier="A",
        base_url="https://example.test/data",
        cadence="annual",
        typical_lag_days=0,
    )
    metrics: ClassVar[list[MetricDef]] = [
        MetricDef(
            code="fake_pop",
            name="Fake population",
            unit="people",
            description="Fixture-only metric for writer tests.",
        )
    ]

    def __init__(self, value: Decimal = Decimal("100")) -> None:
        self._value = value

    async def smoke_test(self) -> SmokeResult:
        return SmokeResult(ok=True, status="SUCCESS", detail="fake", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            metric_code="fake_pop",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=self._value,
            vintage="v1",
            retrieval_url="https://example.test/data/pop",
        )
