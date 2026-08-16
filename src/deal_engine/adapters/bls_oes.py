"""BLS Occupational Employment and Wage Statistics for the subject MSA."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import (
    OES_DATATYPE_EMPLOYMENT,
    OES_DATATYPE_MEDIAN_ANNUAL_WAGE,
    OES_END_YEAR,
    OES_INDUSTRY_ALL,
    OES_OCC_ALL,
    OES_OCC_CONSTRUCTION,
    OES_POST_URL,
    OES_START_YEAR,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _OesDatum(BaseModel):
    model_config = ConfigDict(extra="ignore")
    year: str
    period: str
    value: str


class _OesSeries(BaseModel):
    model_config = ConfigDict(extra="ignore")
    seriesID: str
    data: list[_OesDatum]


class _OesResults(BaseModel):
    model_config = ConfigDict(extra="ignore")
    series: list[_OesSeries]


class _OesPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str
    Results: _OesResults | dict[str, Any] | None = None


def oes_series_id(cbsa: str, occupation: str, datatype: str) -> str:
    area = cbsa.zfill(7)
    return f"OEUM{area}{OES_INDUSTRY_ALL}{occupation}{datatype}"


class BlsOesAdapter:
    code = "bls_oes"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"cbsa"})
    source = SourceDef(
        code="bls_oes",
        name="BLS Occupational Employment and Wage Statistics",
        tier="B",
        base_url="https://api.bls.gov",
        cadence="annual",
        typical_lag_days=270,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="oes_all_employment",
            name="OEWS all-occupations employment",
            unit="jobs",
            description="OEWS employment for all occupations, all industries, MSA.",
        ),
        MetricDef(
            code="oes_all_median_annual_wage",
            name="OEWS all-occupations median annual wage",
            unit="usd",
            description="OEWS annual median wage for all occupations, MSA.",
        ),
        MetricDef(
            code="oes_construction_median_annual_wage",
            name="OEWS construction median annual wage",
            unit="usd",
            description="OEWS annual median wage for occupation 47-0000, MSA.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str = "") -> None:
        self._client = client
        self._api_key = api_key

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "POST", OES_POST_URL, json={"seriesid": []})
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(OES_POST_URL, response.status_code, ok_detail="BLS OEWS API reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        cbsa = (geo.cbsa or "").strip()
        if not cbsa:
            raise AdapterBlockedError(self.code, "OEWS requires a CBSA; not filled from county")
        series_map = {
            oes_series_id(cbsa, OES_OCC_ALL, OES_DATATYPE_EMPLOYMENT): "oes_all_employment",
            oes_series_id(cbsa, OES_OCC_ALL, OES_DATATYPE_MEDIAN_ANNUAL_WAGE): "oes_all_median_annual_wage",
            oes_series_id(
                cbsa, OES_OCC_CONSTRUCTION, OES_DATATYPE_MEDIAN_ANNUAL_WAGE
            ): "oes_construction_median_annual_wage",
        }
        body: dict[str, Any] = {
            "seriesid": list(series_map),
            "startyear": str(OES_START_YEAR),
            "endyear": str(OES_END_YEAR),
        }
        if self._api_key:
            body["registrationkey"] = self._api_key
        try:
            response = await request_with_retry(self._client, "POST", OES_POST_URL, json=body)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {OES_POST_URL}")
        try:
            payload = _OesPayload.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if payload.status != "REQUEST_SUCCEEDED":
            raise AdapterBlockedError(self.code, f"BLS OEWS status {payload.status}")
        results = payload.Results
        if isinstance(results, _OesResults):
            series_list = results.series
        elif isinstance(results, dict):
            try:
                series_list = _OesResults.model_validate(results).series
            except ValidationError:
                series_list = []
        else:
            series_list = []
        wrote = 0
        for series in series_list:
            metric = series_map.get(series.seriesID)
            if metric is None:
                continue
            latest = _latest_annual(series.data)
            if latest is None:
                continue
            year, value = latest
            wrote += 1
            yield Observation(
                geo_type="cbsa",
                geo_code=cbsa,
                geo_name=geo.names.get("cbsa"),
                metric_code=metric,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=str(year),
                retrieval_url=OES_POST_URL,
            )
        if wrote == 0:
            raise AdapterBlockedError(self.code, f"OEWS returned no annual values for CBSA {cbsa}")


def _latest_annual(rows: list[_OesDatum]) -> tuple[int, Decimal] | None:
    best: tuple[int, Decimal] | None = None
    for row in rows:
        if row.period != "A01" or row.value in {"", "-"}:
            continue
        try:
            year = int(row.year)
            value = Decimal(row.value.replace(",", ""))
        except (InvalidOperation, ValueError):
            continue
        if best is None or year > best[0]:
            best = (year, value)
    return best
