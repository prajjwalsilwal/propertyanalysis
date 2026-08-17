"""ACS 5-year. County + tract + rings from www2; API dual-path when keyed."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urlencode

import httpx

from deal_engine.adapters.census_table import parse_census_table
from deal_engine.constants import (
    ACS_DUAL_PATH_REL_TOLERANCE,
    ACS_VINTAGE_YEAR,
    API_SMOKE_COUNTY_FIPS,
    GAZETTEER_TRACT_ZIP_URL,
    RING_MILES,
    RING_MIN_POPULATION,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.geo.gazetteer import (
    internal_point,
    land_area_sqmi,
    tract_records_for_county,
    unzip_first_text,
)
from deal_engine.geo.rings import area_weighted_mean_with_moe, sum_with_moe, tracts_in_ring
from deal_engine.http_client import http_smoke, redact_secrets, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

ACS_BASE = "https://api.census.gov/data"
ACS_SUMMARY_DIR = (
    f"https://www2.census.gov/programs-surveys/acs/summary_file/{ACS_VINTAGE_YEAR}"
    "/table-based-SF/data/5YRData"
)
ACS_FIVE_YEAR_SPAN = 4
# Census API rejects get= lists longer than 50 columns. Keep NAME + E/M pairs under that.
ACS_API_MAX_GET_COLUMNS = 50
# NAME consumes one slot; each variable needs estimate + margin (2 columns).
ACS_API_MAX_VARS_PER_REQUEST = (ACS_API_MAX_GET_COLUMNS - 1) // 2

# Estimate + margin pairs. Codes are declared below; E/M suffixes are Census ACS convention.
ACS_VARIABLES: tuple[tuple[str, str, str, str], ...] = (
    ("B01003_001", "acs_total_pop", "people", "Total population"),
    ("B11001_001", "acs_households", "households", "Total households"),
    ("B25003_001", "acs_occupied_units", "units", "Occupied housing units"),
    ("B25003_003", "acs_renter_occupied", "units", "Renter-occupied housing units"),
    ("B25070_001", "acs_rent_burden_universe", "households", "Gross rent as % of income universe"),
    ("B25070_007", "acs_rent_burden_30_34", "households", "Rent 30.0-34.9% of income"),
    ("B25070_008", "acs_rent_burden_35_39", "households", "Rent 35.0-39.9% of income"),
    ("B25070_009", "acs_rent_burden_40_49", "households", "Rent 40.0-49.9% of income"),
    ("B25070_010", "acs_rent_burden_50_plus", "households", "Rent 50%+ of income"),
    ("B25070_011", "acs_rent_burden_not_computed", "households", "Rent burden not computed"),
    ("B19013_001", "acs_median_hh_income", "usd", "Median household income"),
    ("B25064_001", "acs_median_gross_rent", "usd", "Median gross rent"),
    ("B25119_002", "acs_median_hh_income_owner", "usd", "Median household income, owner-occupied"),
    ("B25119_003", "acs_median_hh_income_renter", "usd", "Median household income, renter-occupied"),
    ("B25002_001", "acs_housing_units", "units", "Total housing units (ACS)"),
    ("B25002_003", "acs_vacant_units", "units", "Vacant housing units (ACS, not USPS)"),
    ("B25024_001", "acs_units_in_structure_universe", "units", "Units in structure universe"),
    ("B25024_007", "acs_units_5_9", "units", "Units in 5-9 unit structures"),
    ("B25024_008", "acs_units_10_19", "units", "Units in 10-19 unit structures"),
    ("B25024_009", "acs_units_20_49", "units", "Units in 20-49 unit structures"),
    ("B25024_010", "acs_units_50_plus", "units", "Units in 50+ unit structures"),
    ("B25034_001", "acs_year_built_universe", "units", "Year structure built universe"),
    ("B25034_002", "acs_built_2020_later", "units", "Built 2020 or later"),
    ("B25034_003", "acs_built_2010_2019", "units", "Built 2010 to 2019"),
    ("B25034_004", "acs_built_2000_2009", "units", "Built 2000 to 2009"),
)

ACS_MEDIAN_METRICS: frozenset[str] = frozenset(
    {
        "acs_median_hh_income",
        "acs_median_gross_rent",
        "acs_median_hh_income_owner",
        "acs_median_hh_income_renter",
    }
)


ACS_RATE_METRICS: tuple[MetricDef, ...] = (
    MetricDef(
        code="acs_vacancy_rate",
        name="ACS vacancy rate",
        unit="ratio",
        description="ACS vacant housing units / total housing units. Not USPS vacancy.",
    ),
    MetricDef(
        code="acs_units_5plus_share",
        name="Share of units in 5+ unit structures",
        unit="ratio",
        description="ACS B25024 units in 5+ unit buildings / universe.",
    ),
    MetricDef(
        code="acs_units_20plus_share",
        name="Share of units in 20+ unit structures",
        unit="ratio",
        description="ACS B25024 units in 20+ unit buildings / universe.",
    ),
    MetricDef(
        code="acs_year_built_2000_later_share",
        name="Share of units built 2000 or later",
        unit="ratio",
        description="ACS B25034 units built 2000 or later / universe.",
    ),
)


class CensusACSAdapter:
    code = "census_acs"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county", "place", "tract", "ring"})
    metrics: Sequence[MetricDef] = tuple(
        MetricDef(code=code, name=desc, unit=unit, description=desc)
        for _var, code, unit, desc in ACS_VARIABLES
    ) + ACS_RATE_METRICS

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key
        self.discrepancy_markdown: str = ""
        self.source = SourceDef(
            code="census_acs",
            name="Census ACS 5-year",
            tier="A",
            base_url="https://www2.census.gov",
            cadence="annual",
            typical_lag_days=365,
        )

    def _api_urls(self, county_fips: str) -> list[str]:
        state, county = county_fips[:2], county_fips[2:]
        urls: list[str] = []
        for start in range(0, len(ACS_VARIABLES), ACS_API_MAX_VARS_PER_REQUEST):
            chunk = ACS_VARIABLES[start : start + ACS_API_MAX_VARS_PER_REQUEST]
            get_cols = ["NAME"]
            for var, _code, _unit, _desc in chunk:
                get_cols.append(f"{var}E")
                get_cols.append(f"{var}M")
            assert len(get_cols) <= ACS_API_MAX_GET_COLUMNS
            params = {
                "get": ",".join(get_cols),
                "for": f"county:{county}",
                "in": f"state:{state}",
                "key": self._api_key,
            }
            urls.append(f"{ACS_BASE}/{ACS_VINTAGE_YEAR}/acs/acs5?{urlencode(params)}")
        return urls

    def _api_url(self, county_fips: str) -> str:
        """First chunk URL; prefer `_api_urls` when every variable is required."""
        return self._api_urls(county_fips)[0]

    async def smoke_test(self) -> SmokeResult:
        url = f"{ACS_SUMMARY_DIR}/"
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return http_smoke(url, response.status_code, ok_detail="ACS www2 reachable")
        if self._api_key:
            for api_url in self._api_urls(API_SMOKE_COUNTY_FIPS):
                try:
                    api_response = await request_with_retry(self._client, "GET", api_url)
                except httpx.HTTPError as exc:
                    return SmokeResult(ok=False, status="FAILED", detail=str(exc))
                if api_response.status_code != 200:
                    return http_smoke(api_url, api_response.status_code, ok_detail="ACS API reachable")
                if _looks_like_html(api_response.text):
                    return SmokeResult(
                        ok=False,
                        status="BLOCKED_EXTERNAL",
                        detail=f"ACS returned HTML (missing key or interstitial) {api_url}",
                        http_status=api_response.status_code,
                    )
        return SmokeResult(ok=True, status="SUCCESS", detail="ACS reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        www2 = [obs async for obs in self._fetch_summary(geo)]
        if not self._api_key:
            self.discrepancy_markdown = _skipped_markdown()
            for obs in www2:
                yield obs
            return
        api = [obs async for obs in self._fetch_api(geo)]
        county_www2 = [obs for obs in www2 if obs.geo_type == "county"]
        mismatches = _diff_acs(county_www2, api)
        self.discrepancy_markdown = _discrepancy_markdown(mismatches)
        for obs in www2:
            yield obs
        if mismatches:
            raise UnexpectedPayloadError(
                "ACS www2 and Census API disagree by more than "
                f"{ACS_DUAL_PATH_REL_TOLERANCE:.0%} on {len(mismatches)} metric(s)"
            )

    async def _fetch_api(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        merged: dict[str, str] = {}
        last_url = ""
        for url in self._api_urls(geo.county):
            last_url = url
            response = await request_with_retry(self._client, "GET", url)
            if response.status_code != 200:
                raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
            if _looks_like_html(response.text):
                raise AdapterBlockedError(self.code, f"ACS API returned HTML {url}")
            rows = parse_census_table(response.json())
            if not rows:
                raise AdapterBlockedError(self.code, f"ACS returned zero rows {url}")
            merged.update(rows[0])
        for obs in _observations_from_api_row(geo, merged, redact_secrets(last_url)):
            yield obs

    async def _fetch_summary(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        by_table: dict[str, list[tuple[str, str]]] = {}
        for var, code, _unit, _desc in ACS_VARIABLES:
            table = var.split("_", 1)[0].lower()
            by_table.setdefault(table, []).append((var, code))
        table_rows: dict[str, dict[str, dict[str, str]]] = {}
        last_url = ""
        for table in by_table:
            url = _summary_url(table)
            last_url = url
            response = await request_with_retry(self._client, "GET", url)
            if response.status_code != 200:
                raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
            table_rows[table] = _index_summary_rows(response.text, geo.county)
        county_geo_id = f"0500000US{geo.county}"
        period_start = date(ACS_VINTAGE_YEAR - ACS_FIVE_YEAR_SPAN, 1, 1)
        period_end = date(ACS_VINTAGE_YEAR, 12, 31)
        vintage = f"acs5_{ACS_VINTAGE_YEAR}"
        county_values = _values_for_geo(table_rows, by_table, county_geo_id)
        if not county_values:
            raise AdapterBlockedError(self.code, f"ACS summary file had no {county_geo_id}")
        for _var, code, _unit, _desc in ACS_VARIABLES:
            value, moe = county_values[code]
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=code,
                period_start=period_start,
                period_end=period_end,
                value=value,
                moe=moe,
                vintage=vintage,
                retrieval_url=last_url,
                quality_flag=None if value is not None else "SUPPRESSED",
            )
        for obs in _rate_observations(
            county_values,
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            period_start=period_start,
            period_end=period_end,
            vintage=vintage,
            retrieval_url=last_url,
        ):
            yield obs
        gaz_response = await request_with_retry(self._client, "GET", GAZETTEER_TRACT_ZIP_URL)
        if gaz_response.status_code != 200:
            raise AdapterBlockedError(
                self.code, f"HTTP {gaz_response.status_code} {GAZETTEER_TRACT_ZIP_URL}"
            )
        gaz_rows = tract_records_for_county(unzip_first_text(gaz_response.content), geo.county)
        if not gaz_rows:
            raise AdapterBlockedError(self.code, f"tract gazetteer had no tracts for {geo.county}")

        tract_payloads: list[dict[str, object]] = []
        for gaz in gaz_rows:
            geoid = gaz["GEOID"]
            geo_id = f"1400000US{geoid}"
            values = _values_for_geo(table_rows, by_table, geo_id)
            if not values:
                continue
            lat, lon = internal_point(gaz)
            area = land_area_sqmi(gaz)
            tract_payloads.append(
                {
                    "geoid": geoid,
                    "lat": lat,
                    "lon": lon,
                    "area": area,
                    "values": values,
                }
            )
            for _var, code, _unit, _desc in ACS_VARIABLES:
                value, moe = values[code]
                yield Observation(
                    geo_type="tract",
                    geo_code=geoid,
                    geo_name=geoid,
                    metric_code=code,
                    period_start=period_start,
                    period_end=period_end,
                    value=value,
                    moe=moe,
                    vintage=vintage,
                    retrieval_url=last_url,
                    quality_flag=None if value is not None else "SUPPRESSED",
                )
            for obs in _rate_observations(
                values,
                geo_type="tract",
                geo_code=geoid,
                geo_name=geoid,
                period_start=period_start,
                period_end=period_end,
                vintage=vintage,
                retrieval_url=last_url,
            ):
                yield obs

        if not tract_payloads:
            raise AdapterBlockedError(self.code, f"ACS summary had no tract rows for {geo.county}")

        for miles in RING_MILES:
            ring_inputs: list[dict[str, float | Decimal | str]] = []
            for t in tract_payloads:
                raw_area = t["area"]
                if not isinstance(raw_area, Decimal):
                    raise UnexpectedPayloadError("tract area must be Decimal")
                ring_inputs.append(
                    {
                        "geoid": str(t["geoid"]),
                        "lat": float(t["lat"]),  # type: ignore[arg-type]
                        "lon": float(t["lon"]),  # type: ignore[arg-type]
                        "area": raw_area,
                    }
                )
            members = tracts_in_ring(
                ring_inputs,
                subject_lat=geo.lat,
                subject_lon=geo.lon,
                radius_miles=miles,
            )
            member_geoids = {str(m["geoid"]) for m in members}
            member_payloads = [t for t in tract_payloads if str(t["geoid"]) in member_geoids]
            ring_code = f"{miles}mi"
            for _var, code, _unit, _desc in ACS_VARIABLES:
                value, moe = _aggregate_ring(member_payloads, code)
                yield Observation(
                    geo_type="ring",
                    geo_code=ring_code,
                    geo_name=f"{miles}-mile ring",
                    metric_code=code,
                    period_start=period_start,
                    period_end=period_end,
                    value=value,
                    moe=moe,
                    vintage=f"{vintage}:ring_{miles}mi",
                    retrieval_url=last_url,
                    quality_flag=None if value is not None else "SUPPRESSED",
                    subject_address=geo.address,
                )
            ring_values: dict[str, tuple[Decimal | None, Decimal | None]] = {
                code: _aggregate_ring(member_payloads, code)
                for _var, code, _unit, _desc in ACS_VARIABLES
            }
            for obs in _rate_observations(
                ring_values,
                geo_type="ring",
                geo_code=ring_code,
                geo_name=f"{miles}-mile ring",
                period_start=period_start,
                period_end=period_end,
                vintage=f"{vintage}:ring_{miles}mi",
                retrieval_url=last_url,
                subject_address=geo.address,
            ):
                yield obs


def _share(part: Decimal | None, whole: Decimal | None) -> Decimal | None:
    if part is None or whole is None or whole == 0:
        return None
    return part / whole


def _value_of(
    values: dict[str, tuple[Decimal | None, Decimal | None]], metric: str
) -> Decimal | None:
    pair = values.get(metric)
    if pair is None:
        return None
    return pair[0]


def _rate_observations(
    values: dict[str, tuple[Decimal | None, Decimal | None]],
    *,
    geo_type: str,
    geo_code: str,
    geo_name: str | None,
    period_start: date,
    period_end: date,
    vintage: str,
    retrieval_url: str,
    subject_address: str | None = None,
) -> list[Observation]:
    housing = _value_of(values, "acs_housing_units")
    vacant = _value_of(values, "acs_vacant_units")
    struct_u = _value_of(values, "acs_units_in_structure_universe")
    five_plus = None
    twenty_plus = None
    if struct_u is not None:
        bins_5 = [
            _value_of(values, "acs_units_5_9"),
            _value_of(values, "acs_units_10_19"),
            _value_of(values, "acs_units_20_49"),
            _value_of(values, "acs_units_50_plus"),
        ]
        if all(item is not None for item in bins_5):
            five_plus = sum((item for item in bins_5 if item is not None), Decimal("0"))
        bins_20 = [_value_of(values, "acs_units_20_49"), _value_of(values, "acs_units_50_plus")]
        if all(item is not None for item in bins_20):
            twenty_plus = sum((item for item in bins_20 if item is not None), Decimal("0"))
    built_u = _value_of(values, "acs_year_built_universe")
    built_2000 = None
    if built_u is not None:
        bins_y = [
            _value_of(values, "acs_built_2020_later"),
            _value_of(values, "acs_built_2010_2019"),
            _value_of(values, "acs_built_2000_2009"),
        ]
        if all(item is not None for item in bins_y):
            built_2000 = sum((item for item in bins_y if item is not None), Decimal("0"))
    mapping = (
        ("acs_vacancy_rate", _share(vacant, housing)),
        ("acs_units_5plus_share", _share(five_plus, struct_u)),
        ("acs_units_20plus_share", _share(twenty_plus, struct_u)),
        ("acs_year_built_2000_later_share", _share(built_2000, built_u)),
    )
    out: list[Observation] = []
    for code, value in mapping:
        if value is None:
            continue
        out.append(
            Observation(
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
                metric_code=code,
                period_start=period_start,
                period_end=period_end,
                value=value,
                vintage=vintage,
                retrieval_url=retrieval_url,
                subject_address=subject_address,
            )
        )
    return out


def _ring_population(members: list[dict[str, object]]) -> Decimal:
    total = Decimal("0")
    for member in members:
        values = member["values"]
        assert isinstance(values, dict)
        pop, _moe = values.get("acs_total_pop", (None, None))
        if pop is not None:
            total += pop
    return total


def _aggregate_ring(
    members: list[dict[str, object]], metric_code: str
) -> tuple[Decimal | None, Decimal | None]:
    if _ring_population(members) < Decimal(RING_MIN_POPULATION):
        return None, None
    if metric_code in ACS_MEDIAN_METRICS:
        triples: list[tuple[Decimal, Decimal | None, Decimal]] = []
        for member in members:
            values = member["values"]
            assert isinstance(values, dict)
            value, moe = values[metric_code]
            area = member["area"]
            assert isinstance(area, Decimal)
            if value is None:
                continue
            triples.append((value, moe, area))
        return area_weighted_mean_with_moe(triples)
    pairs: list[tuple[Decimal, Decimal | None]] = []
    for member in members:
        values = member["values"]
        assert isinstance(values, dict)
        value, moe = values[metric_code]
        if value is None:
            continue
        pairs.append((value, moe))
    return sum_with_moe(pairs)


def _values_for_geo(
    table_rows: dict[str, dict[str, dict[str, str]]],
    by_table: dict[str, list[tuple[str, str]]],
    geo_id: str,
) -> dict[str, tuple[Decimal | None, Decimal | None]] | None:
    out: dict[str, tuple[Decimal | None, Decimal | None]] = {}
    saw_any = False
    for table, pairs in by_table.items():
        record = table_rows[table].get(geo_id)
        if record is None:
            continue
        saw_any = True
        for var, code in pairs:
            estimate_key, moe_key = _summary_columns(var)
            out[code] = (
                _decimal_or_none(record.get(estimate_key, "")),
                _decimal_or_none(record.get(moe_key, "")),
            )
    if not saw_any:
        return None
    for _var, code, _unit, _desc in ACS_VARIABLES:
        out.setdefault(code, (None, None))
    return out


def _index_summary_rows(text: str, county_fips: str) -> dict[str, dict[str, str]]:
    lines = text.splitlines()
    if not lines:
        raise UnexpectedPayloadError("ACS summary file was empty")
    header = lines[0].split("|")
    county_id = f"0500000US{county_fips}"
    tract_prefix = f"1400000US{county_fips}"
    out: dict[str, dict[str, str]] = {}
    for line in lines[1:]:
        if not line:
            continue
        parts = line.split("|")
        geo_id = parts[0]
        if geo_id != county_id and not geo_id.startswith(tract_prefix):
            continue
        if len(parts) != len(header):
            raise UnexpectedPayloadError("ACS summary row does not match header")
        out[geo_id] = dict(zip(header, parts, strict=True))
    return out


def _observations_from_api_row(
    geo: GeoKeySet,
    row: dict[str, str],
    url: str,
) -> list[Observation]:
    period_start = date(ACS_VINTAGE_YEAR - ACS_FIVE_YEAR_SPAN, 1, 1)
    period_end = date(ACS_VINTAGE_YEAR, 12, 31)
    vintage = f"acs5_{ACS_VINTAGE_YEAR}"
    out: list[Observation] = []
    for var, code, _unit, _desc in ACS_VARIABLES:
        raw = row.get(f"{var}E", "")
        moe_raw = row.get(f"{var}M", "")
        value = _decimal_or_none(raw)
        moe = _decimal_or_none(moe_raw)
        out.append(
            Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=row.get("NAME") or geo.names.get("county"),
                metric_code=code,
                period_start=period_start,
                period_end=period_end,
                value=value,
                moe=moe,
                vintage=vintage,
                retrieval_url=url,
                quality_flag=None if value is not None else "SUPPRESSED",
            )
        )
    return out


def _summary_url(table: str) -> str:
    return f"{ACS_SUMMARY_DIR}/acsdt5y{ACS_VINTAGE_YEAR}-{table}.dat"


def _summary_columns(var: str) -> tuple[str, str]:
    table, seq = var.split("_", 1)
    return f"{table}_E{seq}", f"{table}_M{seq}"


def _looks_like_html(text: str) -> bool:
    stripped = text.lstrip().lower()
    return stripped.startswith("<!doctype") or stripped.startswith("<html")


def _decimal_or_none(raw: str) -> Decimal | None:
    if raw in {"", "null", "None", "-999999999", "-666666666", "-555555555"}:
        return None
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None


def _rel_diff(left: Decimal | None, right: Decimal | None) -> Decimal:
    if left is None and right is None:
        return Decimal("0")
    if left is None or right is None:
        return Decimal("1")
    denom = max(abs(left), abs(right))
    if denom == 0:
        return Decimal("0")
    return abs(left - right) / denom


def _diff_acs(
    www2: Sequence[Observation],
    api: Sequence[Observation],
) -> list[tuple[str, Decimal | None, Decimal | None, Decimal]]:
    api_by_code = {obs.metric_code: obs.value for obs in api}
    threshold = Decimal(str(ACS_DUAL_PATH_REL_TOLERANCE))
    mismatches: list[tuple[str, Decimal | None, Decimal | None, Decimal]] = []
    for obs in www2:
        if obs.metric_code not in api_by_code:
            continue
        api_value = api_by_code[obs.metric_code]
        rel = _rel_diff(obs.value, api_value)
        if rel > threshold:
            mismatches.append((obs.metric_code, obs.value, api_value, rel))
    return mismatches


def _skipped_markdown() -> str:
    return (
        "# ACS dual-path discrepancies\n\n"
        "Dual-path comparison did not run: `CENSUS_API_KEY` is absent.\n"
        "Stored observations come from the www2 ACS summary files (no-key fallback).\n"
    )


def _discrepancy_markdown(
    mismatches: Sequence[tuple[str, Decimal | None, Decimal | None, Decimal]],
) -> str:
    if not mismatches:
        return (
            "# ACS dual-path discrepancies\n\n"
            "Census API and www2 summary files agree within 1% for all compared ACS variables.\n"
            "www2 remains the stored path (no-key fallback).\n"
        )
    lines = [
        "# ACS dual-path discrepancies\n",
        f"**FAILED:** Census API and www2 summary files disagree by more than 1% on {len(mismatches)} metric(s).\n",
        "| metric | www2 | api | rel_diff |",
        "|--------|------|-----|----------|",
    ]
    for code, www2, api, rel in mismatches:
        lines.append(f"| {code} | {www2} | {api} | {rel:.2%} |")
    lines.append("")
    return "\n".join(lines)
