"""BLS QCEW area CSV. No key. All NAICS rows for the county."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from deal_engine.constants import QCEW_QUARTER, QCEW_YEAR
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
    supported_geo_types = frozenset({"county"})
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
            description="County QCEW month-3 employment, all ownerships, NAICS 10.",
        ),
        MetricDef(
            code="qcew_emp_23",
            name="QCEW employment NAICS 23",
            unit="jobs",
            description="County QCEW month-3 construction employment.",
        ),
        MetricDef(
            code="qcew_emp_by_naics",
            name="QCEW employment by NAICS",
            unit="jobs",
            description="County QCEW month-3 employment; industry_code in value_text.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, county_fips: str) -> str:
        return f"{QCEW_BASE}/{QCEW_YEAR}/{QCEW_QUARTER}/area/{county_fips}.csv"

    async def smoke_test(self) -> SmokeResult:
        url = self._url("11001")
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
        if "area_fips" not in response.text[:500]:
            return SmokeResult(ok=False, status="FAILED", detail="QCEW CSV missing area_fips header")
        return SmokeResult(ok=True, status="SUCCESS", detail="QCEW reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        period_start, period_end = _quarter_bounds(QCEW_YEAR, QCEW_QUARTER)
        vintage = f"{QCEW_YEAR}Q{QCEW_QUARTER}"
        reader = csv.DictReader(io.StringIO(response.text))
        if reader.fieldnames is None or "area_fips" not in reader.fieldnames:
            raise UnexpectedPayloadError("QCEW CSV missing required columns")
        yielded = 0
        for raw in reader:
            try:
                row = _QcewRow.model_validate(raw)
            except ValidationError as exc:
                raise UnexpectedPayloadError(str(exc)) from exc
            if row.own_code != "0":
                continue
            emp = _parse_emp(row.month3_emplvl)
            flag = "SUPPRESSED" if row.disclosure_code == "N" or emp is None else None
            if row.industry_code == "10":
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
                yielded += 1
            elif row.industry_code == "23":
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
                yielded += 1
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
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"QCEW parsed zero usable rows {url}")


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
