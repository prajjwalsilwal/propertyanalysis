"""BLS QCEW area CSV. County + US. All-ownership total and private industry detail."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from deal_engine.constants import (
    API_SMOKE_COUNTY_FIPS,
    QCEW_AGGLVL_COUNTY_2DIGIT,
    QCEW_AGGLVL_US_2DIGIT,
    QCEW_OWN_ALL,
    QCEW_OWN_PRIVATE,
    QCEW_QUARTER,
    QCEW_US_AREA_FIPS,
    QCEW_YEAR,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

QCEW_BASE = "https://data.bls.gov/cew/data/api"


class _QcewRow(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    area_fips: str
    industry_code: str
    own_code: str
    agglvl_code: str
    year: str
    qtr: str
    disclosure_code: str = ""
    month3_emplvl: str = Field(default="")
    total_qtrly_wages: str = Field(default="")


class BlsQcewAdapter:
    code = "bls_qcew"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county", "nation"})
    source = SourceDef(
        code="bls_qcew",
        name="BLS Quarterly Census of Employment and Wages",
        tier="A",
        base_url="https://data.bls.gov",
        cadence="quarterly",
        typical_lag_days=180,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="qcew_emp_total",
            name="QCEW employment total",
            unit="jobs",
            description="County QCEW month-3 employment, all ownerships (own_code=0), NAICS 10.",
        ),
        MetricDef(
            code="qcew_emp_23",
            name="QCEW employment NAICS 23",
            unit="jobs",
            description="County QCEW month-3 private (own_code=5) construction employment.",
        ),
        MetricDef(
            code="qcew_emp_private_total",
            name="QCEW private employment total",
            unit="jobs",
            description="County QCEW month-3 private (own_code=5) employment, NAICS 10.",
        ),
        MetricDef(
            code="qcew_emp_by_naics",
            name="QCEW employment by NAICS",
            unit="jobs",
            description="County private 2-digit NAICS month-3 employment; industry_code in value_text.",
        ),
        MetricDef(
            code="qcew_emp_us_total",
            name="QCEW US private employment total",
            unit="jobs",
            description="US QCEW month-3 private employment, NAICS 10 (LQ denominator).",
        ),
        MetricDef(
            code="qcew_emp_us_23",
            name="QCEW US private NAICS 23",
            unit="jobs",
            description="US QCEW month-3 private construction employment (LQ denominator).",
        ),
        MetricDef(
            code="qcew_emp_us_by_naics",
            name="QCEW US employment by NAICS",
            unit="jobs",
            description="US private 2-digit NAICS month-3 employment; industry_code in value_text.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, area_fips: str) -> str:
        return f"{QCEW_BASE}/{QCEW_YEAR}/{QCEW_QUARTER}/area/{area_fips}.csv"

    async def smoke_test(self) -> SmokeResult:
        url = self._url(API_SMOKE_COUNTY_FIPS)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"HTTP {response.status_code} {url}",
                http_status=response.status_code,
            )
        if "area_fips" not in response.text[:500]:
            return SmokeResult(ok=False, status="FAILED", detail="QCEW CSV missing area_fips header")
        return SmokeResult(ok=True, status="SUCCESS", detail="QCEW reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        period_start, period_end = _quarter_bounds(QCEW_YEAR, QCEW_QUARTER)
        vintage = f"{QCEW_YEAR}Q{QCEW_QUARTER}"
        county_url = self._url(geo.county)
        county_text = await _get_csv(self._client, county_url, self.code)
        yielded = 0
        async for obs in _iter_county_rows(
            county_text,
            geo=geo,
            url=county_url,
            period_start=period_start,
            period_end=period_end,
            vintage=vintage,
        ):
            yielded += 1
            yield obs
        us_url = self._url(QCEW_US_AREA_FIPS)
        us_text = await _get_csv(self._client, us_url, self.code)
        async for obs in _iter_us_rows(
            us_text,
            url=us_url,
            period_start=period_start,
            period_end=period_end,
            vintage=vintage,
        ):
            yielded += 1
            yield obs
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"QCEW parsed zero usable rows {county_url}")


async def _get_csv(client: httpx.AsyncClient, url: str, code: str) -> str:
    response = await request_with_retry(client, "GET", url)
    if response.status_code != 200:
        raise AdapterBlockedError(code, f"HTTP {response.status_code} {url}")
    return response.text


async def _iter_county_rows(
    text: str,
    *,
    geo: GeoKeySet,
    url: str,
    period_start: date,
    period_end: date,
    vintage: str,
) -> AsyncIterator[Observation]:
    for row in _parse_rows(text):
        emp = _parse_emp(row.month3_emplvl)
        flag = "SUPPRESSED" if row.disclosure_code == "N" or emp is None else None
        if row.own_code == QCEW_OWN_ALL and row.industry_code == "10":
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="qcew_emp_total",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                vintage=vintage,
                retrieval_url=url,
                quality_flag=flag,
            )
            continue
        if row.own_code != QCEW_OWN_PRIVATE:
            continue
        if row.industry_code == "10":
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="qcew_emp_private_total",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                vintage=vintage,
                retrieval_url=url,
                quality_flag=flag,
            )
        if row.industry_code == "23" and row.agglvl_code == QCEW_AGGLVL_COUNTY_2DIGIT:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="qcew_emp_23",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                vintage=vintage,
                retrieval_url=url,
                quality_flag=flag,
            )
        if len(row.industry_code) == 2 and row.agglvl_code == QCEW_AGGLVL_COUNTY_2DIGIT:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="qcew_emp_by_naics",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                value_text=row.industry_code,
                vintage=f"{vintage}:{row.industry_code}",
                retrieval_url=url,
                quality_flag=flag,
            )


async def _iter_us_rows(
    text: str,
    *,
    url: str,
    period_start: date,
    period_end: date,
    vintage: str,
) -> AsyncIterator[Observation]:
    for row in _parse_rows(text):
        if row.own_code != QCEW_OWN_PRIVATE:
            continue
        emp = _parse_emp(row.month3_emplvl)
        flag = "SUPPRESSED" if row.disclosure_code == "N" or emp is None else None
        if row.industry_code == "10":
            yield Observation(
                geo_type="nation",
                geo_code=QCEW_US_AREA_FIPS,
                geo_name="United States",
                metric_code="qcew_emp_us_total",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                vintage=vintage,
                retrieval_url=url,
                quality_flag=flag,
            )
        if row.industry_code == "23" and row.agglvl_code == QCEW_AGGLVL_US_2DIGIT:
            yield Observation(
                geo_type="nation",
                geo_code=QCEW_US_AREA_FIPS,
                geo_name="United States",
                metric_code="qcew_emp_us_23",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                vintage=vintage,
                retrieval_url=url,
                quality_flag=flag,
            )
        if len(row.industry_code) == 2 and row.agglvl_code == QCEW_AGGLVL_US_2DIGIT:
            yield Observation(
                geo_type="nation",
                geo_code=QCEW_US_AREA_FIPS,
                geo_name="United States",
                metric_code="qcew_emp_us_by_naics",
                period_start=period_start,
                period_end=period_end,
                value=emp,
                value_text=row.industry_code,
                vintage=f"{vintage}:{row.industry_code}",
                retrieval_url=url,
                quality_flag=flag,
            )


def _parse_rows(text: str) -> list[_QcewRow]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "area_fips" not in reader.fieldnames:
        raise UnexpectedPayloadError("QCEW CSV missing required columns")
    out: list[_QcewRow] = []
    for raw in reader:
        try:
            out.append(_QcewRow.model_validate(raw))
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
    return out


def _quarter_bounds(year: int, quarter: int) -> tuple[date, date]:
    start_month = (quarter - 1) * 3 + 1
    end_month = start_month + 2
    if end_month == 12:
        end = date(year, 12, 31)
    else:
        end = date(year, end_month + 1, 1) - timedelta(days=1)
    return date(year, start_month, 1), end


def _parse_emp(raw: str) -> Decimal | None:
    if raw in {"", ".", "NA"}:
        return None
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
