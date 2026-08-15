"""LEHD LODES8 workplace and residence area characteristics."""

from __future__ import annotations

import csv
import gzip
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import LODES_CNS_TO_NAICS, LODES_VINTAGE_YEAR, STATE_FIPS_TO_STUSAB
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

LODES_BASE = "https://lehd.ces.census.gov/data/lodes/LODES8"


def lodes_wac_url(state_fips: str, year: int = LODES_VINTAGE_YEAR) -> str:
    st = _state_abbr(state_fips)
    return f"{LODES_BASE}/{st}/wac/{st}_wac_S000_JT00_{year}.csv.gz"


def lodes_rac_url(state_fips: str, year: int = LODES_VINTAGE_YEAR) -> str:
    st = _state_abbr(state_fips)
    return f"{LODES_BASE}/{st}/rac/{st}_rac_S000_JT00_{year}.csv.gz"


def _state_abbr(state_fips: str) -> str:
    st = STATE_FIPS_TO_STUSAB.get(state_fips)
    if st is None:
        msg = f"no LODES state abbreviation for FIPS {state_fips}"
        raise AdapterBlockedError("lehd_lodes", msg)
    return st


class LehdLodesAdapter:
    code = "lehd_lodes"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="lehd_lodes",
        name="LEHD LODES",
        tier="B",
        base_url="https://lehd.ces.census.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="lodes_jobs_at_work",
            name="LODES jobs at workplace",
            unit="jobs",
            description="Sum of LODES8 WAC C000 (all jobs) for census blocks in the county.",
        ),
        MetricDef(
            code="lodes_jobs_by_naics",
            name="LODES workplace jobs by NAICS sector",
            unit="jobs",
            description=(
                "Sum of LODES8 WAC CNS01-CNS20 for census blocks in the county. "
                "value_text is the NAICS sector code."
            ),
        ),
        MetricDef(
            code="lodes_jobs_at_home",
            name="LODES jobs held by residents",
            unit="jobs",
            description="Sum of LODES8 RAC C000 (jobs held by residents) for census blocks in the county.",
        ),
        MetricDef(
            code="lodes_residents_by_naics",
            name="LODES resident jobs by NAICS sector",
            unit="jobs",
            description=(
                "Sum of LODES8 RAC CNS01-CNS20 for census blocks in the county. "
                "value_text is the NAICS sector code."
            ),
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        url = lodes_wac_url("22")
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="LODES WAC gzip reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        wac_url = lodes_wac_url(geo.state)
        rac_url = lodes_rac_url(geo.state)
        wac_text = await self._read_gzip(wac_url)
        rac_text = await self._read_gzip(rac_url)
        wac_total, wac_cns = _sum_county(wac_text, geo.county, "w_geocode")
        rac_total, rac_cns = _sum_county(rac_text, geo.county, "h_geocode")
        period_start = date(LODES_VINTAGE_YEAR, 1, 1)
        period_end = date(LODES_VINTAGE_YEAR, 12, 31)
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="lodes_jobs_at_work",
            period_start=period_start,
            period_end=period_end,
            value=wac_total,
            vintage=str(LODES_VINTAGE_YEAR),
            retrieval_url=wac_url,
        )
        for naics, value in wac_cns:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="lodes_jobs_by_naics",
                period_start=period_start,
                period_end=period_end,
                value=value,
                value_text=naics,
                vintage=f"{LODES_VINTAGE_YEAR}:{naics}",
                retrieval_url=wac_url,
            )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="lodes_jobs_at_home",
            period_start=period_start,
            period_end=period_end,
            value=rac_total,
            vintage=str(LODES_VINTAGE_YEAR),
            retrieval_url=rac_url,
        )
        for naics, value in rac_cns:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="lodes_residents_by_naics",
                period_start=period_start,
                period_end=period_end,
                value=value,
                value_text=naics,
                vintage=f"{LODES_VINTAGE_YEAR}:{naics}",
                retrieval_url=rac_url,
            )

    async def _read_gzip(self, url: str) -> str:
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            return gzip.decompress(response.content).decode("utf-8")
        except OSError as exc:
            raise UnexpectedPayloadError(f"LODES payload was not gzip: {exc}") from exc


def _sum_county(
    text: str,
    county_fips: str,
    geocode_col: str,
) -> tuple[Decimal, list[tuple[str, Decimal]]]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or geocode_col not in reader.fieldnames or "C000" not in reader.fieldnames:
        raise UnexpectedPayloadError(f"LODES file missing {geocode_col} or C000")
    total = Decimal("0")
    cns_totals = {cns: Decimal("0") for cns, _naics in LODES_CNS_TO_NAICS}
    present = [cns for cns, _naics in LODES_CNS_TO_NAICS if cns in reader.fieldnames]
    matched = 0
    for raw in reader:
        geocode = raw[geocode_col].strip()
        if len(geocode) < 5 or geocode[:5] != county_fips:
            continue
        try:
            total += Decimal(raw["C000"].strip())
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"LODES C000 was non-numeric: {raw['C000']!r}") from exc
        for cns in present:
            cell = raw[cns].strip()
            if cell == "":
                continue
            try:
                cns_totals[cns] += Decimal(cell)
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"LODES {cns} was non-numeric: {cell!r}") from exc
        matched += 1
    if matched == 0:
        raise AdapterBlockedError("lehd_lodes", f"LODES had no blocks for county {county_fips}")
    sectors = [(naics, cns_totals[cns]) for cns, naics in LODES_CNS_TO_NAICS if cns in present]
    return total, sectors
