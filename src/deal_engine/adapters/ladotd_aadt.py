"""LaDOTD AADT: nearest polyline vertex inside the 3-mile ring."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import LADOTD_AADT_QUERY_URL, METERS_PER_MILE, RING_RADIUS_MILES
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.geo.distance import haversine_meters
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _AadtFeature(BaseModel):
    model_config = ConfigDict(extra="ignore")
    attributes: dict[str, Any]
    geometry: dict[str, Any] | None = None


class _AadtPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    features: list[_AadtFeature] | None = None
    error: dict[str, Any] | None = None


class LadotdAadtAdapter:
    code = "ladotd_aadt"
    tier: Literal["A", "B", "C", "D"] = "C"
    supported_geo_types = frozenset({"ring"})
    source = SourceDef(
        code="ladotd_aadt",
        name="LaDOTD AADT",
        tier="C",
        base_url="https://maps.dotd.la.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="aadt_nearest",
            name="Nearest AADT",
            unit="vehicles_per_day",
            description="AADT on the nearest LaDOTD segment vertex inside the 3-mile ring. value_text is RouteID.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, lat: float, lon: float) -> str:
        query = urlencode(
            {
                "f": "json",
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "distance": str(RING_RADIUS_MILES),
                "units": "esriSRUnit_StatuteMile",
                "outFields": "AADT,AADTStationNum,RouteID,DataYear",
                "returnGeometry": "true",
                "outSR": "4326",
            }
        )
        return f"{LADOTD_AADT_QUERY_URL}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = LADOTD_AADT_QUERY_URL.rsplit("/", 1)[0]
        try:
            response = await request_with_retry(self._client, "GET", f"{url}?f=pjson")
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="LaDOTD AADT layer reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if str(geo.state).zfill(2) != "22":
            raise AdapterBlockedError(
                self.code,
                f"LaDOTD AADT is Louisiana-only; subject state FIPS {geo.state} is outside LA",
            )
        url = self._url(geo.lat, geo.lon)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        try:
            body: Any = response.json()
        except ValueError as exc:
            raise AdapterBlockedError(self.code, f"non-JSON AADT response HTTP {response.status_code}") from exc
        try:
            payload = _AadtPayload.model_validate(body)
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if response.status_code != 200 or payload.error:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url} {payload.error}")
        nearest: tuple[float, dict[str, Any], Decimal] | None = None
        for feature in payload.features or []:
            aadt = _decimal(feature.attributes.get("AADT"))
            vertex = _first_vertex(feature.geometry)
            if aadt is None or vertex is None:
                continue
            dist = haversine_meters(geo.lat, geo.lon, vertex[0], vertex[1])
            if dist > RING_RADIUS_MILES * METERS_PER_MILE:
                continue
            if nearest is None or dist < nearest[0]:
                nearest = (dist, feature.attributes, aadt)
        if nearest is None:
            raise AdapterBlockedError(self.code, "LaDOTD AADT had no segment with AADT inside the 3-mile ring")
        _dist, attrs, aadt = nearest
        year_raw = attrs.get("DataYear")
        try:
            year = int(year_raw) if year_raw not in (None, "") else date.today().year
        except (TypeError, ValueError):
            year = date.today().year
        yield Observation(
            geo_type="ring",
            geo_code="3mi",
            geo_name="3-mile ring",
            metric_code="aadt_nearest",
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=aadt,
            value_text=str(attrs.get("RouteID") or "").strip() or None,
            vintage=str(year),
            retrieval_url=url,
            subject_address=geo.address,
        )


def _first_vertex(geometry: dict[str, Any] | None) -> tuple[float, float] | None:
    if not geometry:
        return None
    paths = geometry.get("paths")
    if not isinstance(paths, list) or not paths:
        return None
    first = paths[0]
    if not isinstance(first, list) or not first:
        return None
    point = first[0]
    if not isinstance(point, list) or len(point) < 2:
        return None
    try:
        lon = float(point[0])
        lat = float(point[1])
    except (TypeError, ValueError):
        return None
    return lat, lon


def _decimal(raw: object) -> Decimal | None:
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None
