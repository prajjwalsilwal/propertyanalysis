"""BLS Local Area Unemployment Statistics. Series IDs are deterministic; no lookup table."""

from __future__ import annotations

import calendar
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import API_SMOKE_COUNTY_FIPS, LAUS_END_YEAR, LAUS_START_YEAR
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

LAUS_POST_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"

# Measure codes appended to LAUCN + 5-digit county FIPS + 0000000.
LAUS_MEASURES: tuple[tuple[str, str, str, str], ...] = (
    ("03", "laus_unemp_rate", "percent", "County unemployment rate, not seasonally adjusted."),
    ("04", "laus_unemployed", "people", "County unemployed persons, not seasonally adjusted."),
    ("05", "laus_employed", "people", "County employed persons, not seasonally adjusted."),
    ("06", "laus_labor_force", "people", "County civilian labor force, not seasonally adjusted."),
)


def laus_series_id(county_fips: str, measure: str) -> str:
    """LAUCN + 5-digit county FIPS + 0000000 + 3-digit measure (03 unemployment rate)."""
    return f"LAUCN{county_fips}0000000{measure.zfill(3)}"


class _LausDatum(BaseModel):
    model_config = ConfigDict(extra="ignore")
    year: str
    period: str
    value: str
    periodName: str | None = None


class _LausSeries(BaseModel):
    model_config = ConfigDict(extra="ignore")
    seriesID: str
    data: list[_LausDatum]


class _LausResults(BaseModel):
    model_config = ConfigDict(extra="ignore")
    series: list[_LausSeries]


class _LausPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str
    Results: _LausResults | dict[str, Any] | None = None
    message: list[str] | None = None


class BlsLausAdapter:
    code = "bls_laus"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="bls_laus",
        name="BLS Local Area Unemployment Statistics",
        tier="B",
        base_url="https://api.bls.gov",
        cadence="monthly",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = tuple(
        MetricDef(code=code, name=code.replace("_", " "), unit=unit, description=desc)
        for _measure, code, unit, desc in LAUS_MEASURES
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str = "") -> None:
        self._client = client
        self._api_key = api_key

    def _body(self, county_fips: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "seriesid": [laus_series_id(county_fips, measure) for measure, _c, _u, _d in LAUS_MEASURES],
            "startyear": str(LAUS_START_YEAR),
            "endyear": str(LAUS_END_YEAR),
        }
        if self._api_key:
            payload["registrationkey"] = self._api_key
        return payload

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(
                self._client,
                "POST",
                LAUS_POST_URL,
                json=self._body(API_SMOKE_COUNTY_FIPS),
            )
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(LAUS_POST_URL, response.status_code, ok_detail="LAUS API reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        body = self._body(geo.county)
        response = await request_with_retry(self._client, "POST", LAUS_POST_URL, json=body)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {LAUS_POST_URL}")
        try:
            payload = _LausPayload.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if payload.status != "REQUEST_SUCCEEDED":
            raise AdapterBlockedError(
                self.code,
                f"BLS status {payload.status} {LAUS_POST_URL}; {payload.message}",
            )
        if payload.Results is None:
            raise UnexpectedPayloadError("LAUS payload missing Results")
        if isinstance(payload.Results, _LausResults):
            results = payload.Results
        else:
            try:
                results = _LausResults.model_validate(payload.Results)
            except ValidationError as exc:
                raise UnexpectedPayloadError(str(exc)) from exc
        measure_by_series = {
            laus_series_id(geo.county, measure): (code, unit)
            for measure, code, unit, _desc in LAUS_MEASURES
        }
        yielded = 0
        for series in results.series:
            mapped = measure_by_series.get(series.seriesID)
            if mapped is None:
                continue
            metric_code, _unit = mapped
            point = _latest_numeric(series.data)
            if point is None:
                raise AdapterBlockedError(
                    self.code,
                    f"LAUS series {series.seriesID} had no numeric monthly value",
                )
            year = int(point.year)
            month = int(point.period.replace("M", ""))
            period_start = date(year, month, 1)
            period_end = date(year, month, calendar.monthrange(year, month)[1])
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric_code,
                period_start=period_start,
                period_end=period_end,
                value=Decimal(point.value),
                vintage=f"{point.year}-{point.period}",
                retrieval_url=LAUS_POST_URL,
            )
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"LAUS returned no mapped series {LAUS_POST_URL}")


def _latest_numeric(rows: Sequence[_LausDatum]) -> _LausDatum | None:
    usable: list[_LausDatum] = []
    for row in rows:
        if row.period.startswith("M") and row.value not in {"", "-"}:
            try:
                Decimal(row.value)
            except (InvalidOperation, ValueError):
                continue
            usable.append(row)
    if not usable:
        return None
    return max(usable, key=lambda r: (int(r.year), int(r.period.replace("M", ""))))
