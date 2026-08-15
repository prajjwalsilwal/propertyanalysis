"""USGS 3DEP Elevation Point Query Service. No key."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

EPQS_BASE = "https://epqs.nationalmap.gov/v1/json"


class _EpqsLocation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    x: float
    y: float


class _EpqsPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    location: _EpqsLocation | None = None
    value: Any
    units: str | None = None


class UsgsElevationAdapter:
    code = "usgs_elevation"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"block"})
    source = SourceDef(
        code="usgs_elevation",
        name="USGS 3DEP Elevation Point Query",
        tier="A",
        base_url="https://epqs.nationalmap.gov",
        cadence="on_demand",
        typical_lag_days=0,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="elevation_ft",
            name="Point elevation (feet)",
            unit="ft",
            description="3DEP elevation at the subject coordinates, feet.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, lat: float, lon: float) -> str:
        query = urlencode({"x": lon, "y": lat, "wkid": "4326", "units": "Feet"})
        return f"{EPQS_BASE}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = self._url(38.8977, -77.0365)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(
                ok=False,
                status="BLOCKED",
                detail=f"HTTP {response.status_code} {url}",
                http_status=response.status_code,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="EPQS reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._url(geo.lat, geo.lon)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            payload = _EpqsPayload.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        try:
            value = Decimal(str(payload.value))
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"non-numeric elevation: {payload.value!r}") from exc
        today = date.today()
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            geo_name=geo.names.get("block"),
            metric_code="elevation_ft",
            period_start=today,
            period_end=today,
            value=value,
            vintage="3DEP",
            retrieval_url=url,
            value_text=payload.units,
        )
