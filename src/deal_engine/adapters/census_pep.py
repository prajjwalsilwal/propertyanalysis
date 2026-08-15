"""Census Population Estimates Program. County + place on www2; no API key."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import (
    GAZETTEER_PLACE_ZIP_URL,
    PEP_CENSUS_BASE_YEAR,
    PEP_COUNTY_CSV_URL,
    PEP_PLACE_CSV_URL_TEMPLATE,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.geo.gazetteer import land_area_sqmi, place_record, unzip_first_text
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

_ESTIMATES_BASE_COL = "ESTIMATESBASE2020"
_INCORPORATED_PLACE_SUMLEV = "162"


class CensusPEPAdapter:
    code = "census_pep"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county", "place"})
    source = SourceDef(
        code="census_pep",
        name="Census Population Estimates",
        tier="A",
        base_url="https://www2.census.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="pep_population",
            name="PEP population",
            unit="people",
            description="Vintage population estimate for the county.",
        ),
        MetricDef(
            code="pep_estimates_base_2020",
            name="2020 Census estimates base",
            unit="people",
            description="PEP ESTIMATESBASE2020 (Census 2020 estimates base) for county and place.",
        ),
        MetricDef(
            code="land_area_sqmi",
            name="Land area (square miles)",
            unit="sq_mi",
            description="2020 Census gazetteer land area for the incorporated place.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str = "") -> None:
        self._client = client
        _ = api_key

    def _place_url(self, state_fips: str) -> str:
        return PEP_PLACE_CSV_URL_TEMPLATE.format(state=state_fips.zfill(2))

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", PEP_COUNTY_CSV_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(PEP_COUNTY_CSV_URL, response.status_code, ok_detail="PEP county CSV reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        county_text = await _get_text(self._client, PEP_COUNTY_CSV_URL, self.code)
        years = _county_year_pops(county_text, geo.county)
        if not years:
            raise AdapterBlockedError(self.code, f"PEP CSV had no rows for {geo.county}")
        base_2020 = _county_estimates_base(county_text, geo.county)
        for year, value in years:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="pep_population",
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=str(year),
                retrieval_url=PEP_COUNTY_CSV_URL,
            )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="pep_estimates_base_2020",
            period_start=date(PEP_CENSUS_BASE_YEAR, 1, 1),
            period_end=date(PEP_CENSUS_BASE_YEAR, 12, 31),
            value=base_2020,
            vintage=_ESTIMATES_BASE_COL,
            retrieval_url=PEP_COUNTY_CSV_URL,
        )
        if geo.place:
            place_url = self._place_url(geo.state)
            place_text = await _get_text(self._client, place_url, self.code)
            gaz_response = await request_with_retry(self._client, "GET", GAZETTEER_PLACE_ZIP_URL)
            if gaz_response.status_code != 200:
                raise AdapterBlockedError(
                    self.code, f"HTTP {gaz_response.status_code} {GAZETTEER_PLACE_ZIP_URL}"
                )
            gaz_text = unzip_first_text(gaz_response.content)
            seen: set[str] = set()
            for place_code in (geo.market_place, geo.place):
                if not place_code or place_code in seen:
                    continue
                seen.add(place_code)
                try:
                    place_base = _place_estimates_base(place_text, place_code)
                except UnexpectedPayloadError:
                    if place_code == geo.market_place:
                        raise
                    continue
                yield Observation(
                    geo_type="place",
                    geo_code=place_code,
                    geo_name=geo.names.get("place") if place_code == geo.place else None,
                    metric_code="pep_estimates_base_2020",
                    period_start=date(PEP_CENSUS_BASE_YEAR, 1, 1),
                    period_end=date(PEP_CENSUS_BASE_YEAR, 12, 31),
                    value=place_base,
                    vintage=_ESTIMATES_BASE_COL,
                    retrieval_url=place_url,
                )
                record = place_record(gaz_text, place_code)
                if record is None:
                    if place_code == geo.market_place:
                        raise AdapterBlockedError(self.code, f"gazetteer had no place {place_code}")
                    continue
                yield Observation(
                    geo_type="place",
                    geo_code=place_code,
                    geo_name=geo.names.get("place") or record.get("NAME"),
                    metric_code="land_area_sqmi",
                    period_start=date(PEP_CENSUS_BASE_YEAR, 1, 1),
                    period_end=date(PEP_CENSUS_BASE_YEAR, 12, 31),
                    value=land_area_sqmi(record),
                    vintage="2020_gazetteer",
                    retrieval_url=GAZETTEER_PLACE_ZIP_URL,
                )


async def _get_text(client: httpx.AsyncClient, url: str, code: str) -> str:
    response = await request_with_retry(client, "GET", url)
    if response.status_code != 200:
        raise AdapterBlockedError(code, f"HTTP {response.status_code} {url}")
    return response.text


def _county_row(text: str, county_fips: str) -> dict[str, str] | None:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise UnexpectedPayloadError("PEP CSV missing header")
    state_fips, county = county_fips[:2], county_fips[2:]
    for raw in reader:
        if raw.get("STATE", "").strip().zfill(2) != state_fips:
            continue
        if raw.get("COUNTY", "").strip().zfill(3) != county:
            continue
        return raw
    return None


def _county_year_pops(text: str, county_fips: str) -> list[tuple[int, Decimal]]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise UnexpectedPayloadError("PEP CSV missing header")
    year_cols = sorted(
        (name for name in reader.fieldnames if name.startswith("POPESTIMATE") and name[len("POPESTIMATE") :].isdigit()),
        key=lambda name: int(name[len("POPESTIMATE") :]),
    )
    if not year_cols:
        raise UnexpectedPayloadError("PEP CSV missing POPESTIMATE columns")
    raw = _county_row(text, county_fips)
    if raw is None:
        return []
    out: list[tuple[int, Decimal]] = []
    for col in year_cols:
        year = int(col[len("POPESTIMATE") :])
        try:
            out.append((year, Decimal(raw[col].strip())))
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"PEP {col} was non-numeric: {raw[col]!r}") from exc
    return out


def _county_estimates_base(text: str, county_fips: str) -> Decimal:
    raw = _county_row(text, county_fips)
    if raw is None:
        raise UnexpectedPayloadError(f"PEP CSV had no county {county_fips}")
    value = raw.get(_ESTIMATES_BASE_COL, "").strip()
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise UnexpectedPayloadError(f"PEP {_ESTIMATES_BASE_COL} was non-numeric: {value!r}") from exc


def _place_estimates_base(text: str, place_geoid: str) -> Decimal:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise UnexpectedPayloadError("PEP place CSV missing header")
    state_fips, place = place_geoid[:2], place_geoid[2:]
    for raw in reader:
        if raw.get("SUMLEV", "").strip() != _INCORPORATED_PLACE_SUMLEV:
            continue
        if raw.get("STATE", "").strip().zfill(2) != state_fips:
            continue
        if raw.get("PLACE", "").strip().zfill(5) != place.zfill(5):
            continue
        value = raw.get(_ESTIMATES_BASE_COL, "").strip()
        try:
            return Decimal(value)
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"PEP place {_ESTIMATES_BASE_COL} was non-numeric: {value!r}") from exc
    raise UnexpectedPayloadError(f"PEP place CSV had no SUMLEV {_INCORPORATED_PLACE_SUMLEV} row for {place_geoid}")
