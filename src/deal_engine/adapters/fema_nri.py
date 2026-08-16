"""FEMA National Risk Index county scores via ArcGIS FeatureServer. No key."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import API_SMOKE_COUNTY_FIPS, NRI_COUNTY_QUERY_URL
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _NriFeature(BaseModel):
    model_config = ConfigDict(extra="ignore")
    attributes: dict[str, Any]


class _NriPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    features: list[_NriFeature]


class FemaNriAdapter:
    code = "fema_nri"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="fema_nri",
        name="FEMA National Risk Index",
        tier="B",
        base_url="https://services.arcgis.com",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="nri_score",
            name="NRI risk score",
            unit="index",
            description="National Risk Index composite score for the county.",
        ),
        MetricDef(
            code="nri_rating",
            name="NRI risk rating",
            unit="text",
            description="National Risk Index qualitative rating for the county.",
        ),
        MetricDef(
            code="nri_eal_score",
            name="NRI expected annual loss score",
            unit="index",
            description="National Risk Index expected annual loss score for the county.",
        ),
        MetricDef(
            code="nri_hurricane_risk_index",
            name="NRI hurricane risk index",
            unit="index",
            description="National Risk Index hurricane risk index.",
        ),
        MetricDef(
            code="nri_hurricane_eal",
            name="NRI hurricane expected annual loss",
            unit="usd",
            description="National Risk Index hurricane expected annual loss dollars.",
        ),
        MetricDef(
            code="nri_strong_wind_risk_index",
            name="NRI strong wind risk index",
            unit="index",
            description="National Risk Index strong wind risk index.",
        ),
        MetricDef(
            code="nri_strong_wind_eal",
            name="NRI strong wind expected annual loss",
            unit="usd",
            description="National Risk Index strong wind expected annual loss dollars.",
        ),
        MetricDef(
            code="nri_coastal_flood_risk_index",
            name="NRI coastal flood risk index",
            unit="index",
            description="National Risk Index coastal flooding risk index.",
        ),
        MetricDef(
            code="nri_coastal_flood_eal",
            name="NRI coastal flood expected annual loss",
            unit="usd",
            description="National Risk Index coastal flooding expected annual loss dollars.",
        ),
        MetricDef(
            code="nri_riverine_flood_risk_index",
            name="NRI riverine flood risk index",
            unit="index",
            description="National Risk Index riverine flooding risk index.",
        ),
        MetricDef(
            code="nri_riverine_flood_eal",
            name="NRI riverine flood expected annual loss",
            unit="usd",
            description="National Risk Index riverine flooding expected annual loss dollars.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, county_fips: str) -> str:
        query = urlencode(
            {
                "where": f"STCOFIPS='{county_fips}'",
                "outFields": (
                    "STCOFIPS,RISK_SCORE,RISK_RATNG,EAL_SCORE,"
                    "HRCN_RISKS,HRCN_EALT,SWND_RISKS,SWND_EALT,"
                    "CFLD_RISKS,CFLD_EALT,IFLD_RISKS,IFLD_EALT"
                ),
                "returnGeometry": "false",
                "f": "json",
            }
        )
        return f"{NRI_COUNTY_QUERY_URL}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = self._url(API_SMOKE_COUNTY_FIPS)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="NRI FeatureServer reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url)
        try:
            body = response.json()
        except ValueError as exc:
            raise AdapterBlockedError(self.code, f"non-JSON NRI response HTTP {response.status_code} {url}") from exc
        arcgis_error = body.get("error") if isinstance(body, dict) else None
        if response.status_code != 200 or arcgis_error:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url} {arcgis_error}")
        try:
            payload = _NriPayload.model_validate(body)
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if not payload.features:
            raise AdapterBlockedError(self.code, f"NRI returned no county feature {url}")
        attrs = payload.features[0].attributes
        today = date.today()
        score = _decimal_or_none(attrs.get("RISK_SCORE"))
        eal = _decimal_or_none(attrs.get("EAL_SCORE"))
        rating = attrs.get("RISK_RATNG")
        if score is None:
            raise AdapterBlockedError(self.code, f"NRI feature missing RISK_SCORE {url}")
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nri_score",
            period_start=today,
            period_end=today,
            value=score,
            vintage="nri",
            retrieval_url=url,
        )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nri_rating",
            period_start=today,
            period_end=today,
            value=None,
            value_text=None if rating is None else str(rating),
            vintage="nri",
            retrieval_url=url,
        )
        if eal is None:
            raise AdapterBlockedError(self.code, f"NRI feature missing EAL_SCORE {url}")
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nri_eal_score",
            period_start=today,
            period_end=today,
            value=eal,
            vintage="nri",
            retrieval_url=url,
        )
        perils = (
            ("HRCN_RISKS", "HRCN_EALT", "nri_hurricane_risk_index", "nri_hurricane_eal"),
            ("SWND_RISKS", "SWND_EALT", "nri_strong_wind_risk_index", "nri_strong_wind_eal"),
            ("CFLD_RISKS", "CFLD_EALT", "nri_coastal_flood_risk_index", "nri_coastal_flood_eal"),
            ("IFLD_RISKS", "IFLD_EALT", "nri_riverine_flood_risk_index", "nri_riverine_flood_eal"),
        )
        for index_field, eal_field, index_metric, eal_metric in perils:
            index_val = _decimal_or_none(attrs.get(index_field))
            eal_val = _decimal_or_none(attrs.get(eal_field))
            if index_val is None and eal_val is None:
                continue
            if index_val is not None:
                yield Observation(
                    geo_type="county",
                    geo_code=geo.county,
                    geo_name=geo.names.get("county"),
                    metric_code=index_metric,
                    period_start=today,
                    period_end=today,
                    value=index_val,
                    vintage="nri",
                    retrieval_url=url,
                )
            if eal_val is not None:
                yield Observation(
                    geo_type="county",
                    geo_code=geo.county,
                    geo_name=geo.names.get("county"),
                    metric_code=eal_metric,
                    period_start=today,
                    period_end=today,
                    value=eal_val,
                    vintage="nri",
                    retrieval_url=url,
                )


def _decimal_or_none(raw: object) -> Decimal | None:
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None
