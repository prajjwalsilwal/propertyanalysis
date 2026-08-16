"""FEMA National Flood Hazard Layer point query. No key. Layer 28 = Flood Hazard Zones."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import NFHL_FLOOD_ZONE_LAYER
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

NFHL_QUERY = (
    f"https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/{NFHL_FLOOD_ZONE_LAYER}/query"
)


class _NfhlFeature(BaseModel):
    model_config = ConfigDict(extra="ignore")
    attributes: dict[str, Any]


class _NfhlPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    features: list[_NfhlFeature]


class FemaNfhlAdapter:
    code = "fema_nfhl"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"block"})
    provides: Sequence[tuple[str, str]] = (("flood_zone", "block"), ("flood_sfha", "block"))
    source = SourceDef(
        code="fema_nfhl",
        name="FEMA National Flood Hazard Layer",
        tier="A",
        base_url="https://hazards.fema.gov",
        cadence="on_demand",
        typical_lag_days=0,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="flood_zone", name="FEMA flood zone", unit="text", description="NFHL FLD_ZONE at the subject point."),
        MetricDef(code="flood_sfha", name="Special flood hazard area", unit="flag", description="NFHL SFHA_TF at the subject point (T/F)."),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, lat: float, lon: float) -> str:
        query = urlencode(
            {
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "FLD_ZONE,ZONE_SUBTY,SFHA_TF",
                "returnGeometry": "false",
                "f": "json",
            }
        )
        return f"{NFHL_QUERY}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = self._url(38.8977, -77.0365)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(ok=False, status="BLOCKED_EXTERNAL", detail=f"HTTP {response.status_code} {url}", http_status=response.status_code)
        return SmokeResult(ok=True, status="SUCCESS", detail="NFHL reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._url(geo.lat, geo.lon)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            payload = _NfhlPayload.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if not payload.features:
            raise AdapterBlockedError(self.code, f"NFHL returned no intersecting flood-zone polygon {url}")
        attrs = payload.features[0].attributes
        zone = str(attrs.get("FLD_ZONE") or "")
        sfha = str(attrs.get("SFHA_TF") or "")
        today = date.today()
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="flood_zone",
            period_start=today,
            period_end=today,
            value=None,
            value_text=zone,
            vintage="NFHL",
            retrieval_url=url,
        )
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="flood_sfha",
            period_start=today,
            period_end=today,
            value=None,
            value_text=sfha,
            vintage="NFHL",
            retrieval_url=url,
        )
