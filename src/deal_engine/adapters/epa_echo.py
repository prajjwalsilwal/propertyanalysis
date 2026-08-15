"""EPA ECHO facility radius search. No key. 3-mile ring around the subject."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import RING_RADIUS_MILES
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

ECHO_BASE = "https://echodata.epa.gov/echo/echo_rest_services.get_facility_info"


class _EchoResults(BaseModel):
    model_config = ConfigDict(extra="ignore")
    Message: str | None = None
    QueryRows: str | None = None
    Facilities: list[dict[str, Any]] | None = None


class _EchoPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    Results: _EchoResults


class EpaEchoAdapter:
    code = "epa_echo"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"block"})
    source = SourceDef(
        code="epa_echo",
        name="EPA ECHO facilities",
        tier="B",
        base_url="https://echodata.epa.gov",
        cadence="on_demand",
        typical_lag_days=7,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="echo_facility_count_3mi",
            name="ECHO facilities within 3 miles",
            unit="count",
            description="EPA ECHO facilities returned for a 3-mile radius around the subject.",
        ),
        MetricDef(
            code="echo_snc_count_3mi",
            name="ECHO SNC facilities within 3 miles",
            unit="count",
            description="ECHO facilities in the 3-mile ring with significant noncompliance flag Y.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, lat: float, lon: float) -> str:
        query = urlencode(
            {
                "output": "JSON",
                "p_lat": lat,
                "p_long": lon,
                "p_radius": RING_RADIUS_MILES,
            }
        )
        return f"{ECHO_BASE}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = self._url(38.8977, -77.0365)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(ok=False, status="BLOCKED", detail=f"HTTP {response.status_code} {url}", http_status=response.status_code)
        return SmokeResult(ok=True, status="SUCCESS", detail="ECHO reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._url(geo.lat, geo.lon)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            payload = _EchoPayload.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        count = Decimal(payload.Results.QueryRows or "0")
        snc = Decimal("0")
        for fac in payload.Results.Facilities or []:
            if str(fac.get("FacSNCFlg", "")).upper() == "Y":
                snc += Decimal("1")
        today = date.today()
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="echo_facility_count_3mi",
            period_start=today,
            period_end=today,
            value=count,
            vintage="echo",
            retrieval_url=url,
        )
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="echo_snc_count_3mi",
            period_start=today,
            period_end=today,
            value=snc,
            vintage="echo",
            retrieval_url=url,
        )
