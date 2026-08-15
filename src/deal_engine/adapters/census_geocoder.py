"""Census Geocoder as an observation source. Uses the already-resolved GeoKeySet URL."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal
from typing import Literal

import httpx

from deal_engine.geo.resolver import smoke_test as geocoder_smoke
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class CensusGeocoderAdapter:
    code = "census_geocoder"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county", "place", "tract", "block"})
    source = SourceDef(
        code="census_geocoder",
        name="Census Geocoder",
        tier="A",
        base_url="https://geocoding.geo.census.gov",
        cadence="on_demand",
        typical_lag_days=0,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="geocoder_lat", name="Geocoded latitude", unit="degrees", description="Subject latitude from Census Geocoder."),
        MetricDef(code="geocoder_lon", name="Geocoded longitude", unit="degrees", description="Subject longitude from Census Geocoder."),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        return await geocoder_smoke(self._client)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        today = date.today()
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="geocoder_lat",
            period_start=today,
            period_end=today,
            value=Decimal(str(geo.lat)),
            vintage="Public_AR_Current",
            retrieval_url=geo.retrieval_url,
        )
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="geocoder_lon",
            period_start=today,
            period_end=today,
            value=Decimal(str(geo.lon)),
            vintage="Public_AR_Current",
            retrieval_url=geo.retrieval_url,
        )
