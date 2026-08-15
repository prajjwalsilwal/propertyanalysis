"""Census Building Permits Survey annual county files. Comma-delimited, not fixed-width."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import BPS_ANNUAL_YEARS
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

BPS_COUNTY_DIR = "https://www2.census.gov/econ/bps/County"


def bps_annual_url(year: int) -> str:
    return f"{BPS_COUNTY_DIR}/co{year}a.txt"


class CensusBpsAdapter:
    code = "census_bps"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="census_bps",
        name="Census Building Permits Survey",
        tier="B",
        base_url="https://www2.census.gov",
        cadence="annual",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="bps_mf_units",
            name="MF units permitted (annual)",
            unit="units",
            description=(
                "Building Permits Survey multifamily *housing units* (not structures) "
                "for each annual *county* file in BPS_ANNUAL_YEARS: 2-unit + 3-4 unit + "
                "5+ unit *Units* columns. One observation per year so the 2025 collapse "
                "is visible. BPS publishes no tract or ring analog; this series is "
                "county-only by construction. Files do not distinguish new construction "
                "from post-disaster rebuild."
            ),
        ),
        MetricDef(
            code="bps_mf_units_t36m",
            name="MF units permitted trailing 36 months",
            unit="units",
            description=(
                "Sum of annual BPS multifamily *housing units* (2+ Units columns) across the "
                "last three annual *county* files (BPS_ANNUAL_YEARS). Verified Calcasieu "
                "2023+2024+2025 = 456+532+20 = 1008 units. County-only by construction; "
                "there is no tract or ring BPS file. Counts units authorized by permit, "
                "not buildings; series does not split disaster rebuild vs new construction."
            ),
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        url = bps_annual_url(BPS_ANNUAL_YEARS[-1])
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="BPS county annual file reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        state_fips, county_fips = geo.county[:2], geo.county[2:]
        by_year: dict[int, Decimal] = {}
        for year in BPS_ANNUAL_YEARS:
            url = bps_annual_url(year)
            response = await request_with_retry(self._client, "GET", url)
            if response.status_code != 200:
                raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
            mf = _mf_units_for_county(response.text, state_fips, county_fips)
            if mf is None:
                raise AdapterBlockedError(self.code, f"BPS file had no row for county {geo.county} {url}")
            by_year[year] = mf
        latest_year = BPS_ANNUAL_YEARS[-1]
        for year in BPS_ANNUAL_YEARS:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="bps_mf_units",
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=by_year[year],
                vintage=str(year),
                retrieval_url=bps_annual_url(year),
            )
        t36 = sum(by_year.values(), Decimal("0"))
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="bps_mf_units_t36m",
            period_start=date(BPS_ANNUAL_YEARS[0], 1, 1),
            period_end=date(latest_year, 12, 31),
            value=t36,
            vintage=f"{BPS_ANNUAL_YEARS[0]}-{latest_year}",
            retrieval_url=bps_annual_url(latest_year),
        )


def _mf_units_for_county(text: str, state_fips: str, county_fips: str) -> Decimal | None:
    reader = csv.reader(io.StringIO(text))
    for raw in reader:
        if len(raw) < 17:
            continue
        if raw[0].strip() in {"Survey", "Date", ""}:
            continue
        if raw[1].strip().zfill(2) != state_fips:
            continue
        if raw[2].strip().zfill(3) != county_fips:
            continue
        two = _parse_count(raw[10])
        three_four = _parse_count(raw[13])
        five_plus = _parse_count(raw[16])
        if two is None or three_four is None or five_plus is None:
            raise UnexpectedPayloadError(
                f"BPS multifamily unit cells were non-numeric: {raw[10]!r} {raw[13]!r} {raw[16]!r}"
            )
        return two + three_four + five_plus
    return None


def _parse_count(raw: str) -> Decimal | None:
    token = raw.strip()
    if token == "":
        return None
    try:
        return Decimal(token)
    except (InvalidOperation, ValueError):
        return None
