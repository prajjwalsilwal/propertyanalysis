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
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

ECHO_BASE = "https://echodata.epa.gov/echo/echo_rest_services.get_facility_info"


class _EchoResults(BaseModel):
    model_config = ConfigDict(extra="ignore")
    Message: str | None = None
    QueryRows: str | None = None
    TRIRows: str | None = None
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
            description="Raw EPA ECHO facility count for a 3-mile radius. Noisy; not the risk signal.",
        ),
        MetricDef(
            code="echo_major_source_count_3mi",
            name="ECHO major sources within 3 miles",
            unit="count",
            description="ECHO facilities in the 3-mile ring whose map icon marks a major source (-MJ-).",
        ),
        MetricDef(
            code="echo_tri_reporter_count_3mi",
            name="ECHO TRI reporters within 3 miles",
            unit="count",
            description="ECHO facilities in the 3-mile ring with TRIFlag=Y.",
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
        return http_smoke(url, response.status_code, ok_detail="ECHO reachable")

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
        facilities = payload.Results.Facilities or []
        total = Decimal(payload.Results.QueryRows or str(len(facilities)))
        major = Decimal("0")
        tri = Decimal("0")
        for fac in facilities:
            icon = str(fac.get("FacMapIcon") or "")
            if "-MJ-" in icon:
                major += Decimal("1")
            if str(fac.get("TRIFlag") or "").upper() == "Y":
                tri += Decimal("1")
        today = date.today()
        geo_code = geo.block or geo.county
        for code, value in (
            ("echo_facility_count_3mi", total),
            ("echo_major_source_count_3mi", major),
            ("echo_tri_reporter_count_3mi", tri),
        ):
            yield Observation(
                geo_type="block",
                geo_code=geo_code,
                metric_code=code,
                period_start=today,
                period_end=today,
                value=value,
                vintage="echo",
                retrieval_url=url,
            )
