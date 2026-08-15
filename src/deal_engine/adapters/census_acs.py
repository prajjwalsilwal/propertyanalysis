"""ACS 5-year via Census API. Requires CENSUS_API_KEY. Captures margins of error."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urlencode

import httpx

from deal_engine.adapters.census_table import parse_census_table
from deal_engine.constants import ACS_VINTAGE_YEAR
from deal_engine.errors import AdapterBlockedError, CredentialRequiredError, UnexpectedPayloadError
from deal_engine.http_client import redact_secrets, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

CENSUS_SIGNUP = "https://api.census.gov/data/key_signup.html"
ACS_BASE = "https://api.census.gov/data"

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
)


class CensusACSAdapter:
    code = "census_acs"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county", "place", "tract"})
    source = SourceDef(
        code="census_acs",
        name="Census ACS 5-year",
        tier="A",
        base_url="https://api.census.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = tuple(
        MetricDef(code=code, name=desc, unit=unit, description=desc)
        for _var, code, unit, desc in ACS_VARIABLES
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key

    def _need_key(self) -> None:
        if not self._api_key:
            raise CredentialRequiredError(self.code, "CENSUS_API_KEY", CENSUS_SIGNUP)

    def _url(self, county_fips: str) -> str:
        state, county = county_fips[:2], county_fips[2:]
        get_cols = ["NAME"]
        for var, _code, _unit, _desc in ACS_VARIABLES:
            get_cols.append(f"{var}E")
            get_cols.append(f"{var}M")
        params = {
            "get": ",".join(get_cols),
            "for": f"county:{county}",
            "in": f"state:{state}",
            "key": self._api_key,
        }
        return f"{ACS_BASE}/{ACS_VINTAGE_YEAR}/acs/acs5?{urlencode(params)}"

    async def smoke_test(self) -> SmokeResult:
        if not self._api_key:
            return SmokeResult(
                ok=False,
                status="BLOCKED_NEEDS_CREDENTIAL",
                detail=f"CENSUS_API_KEY missing; signup {CENSUS_SIGNUP}",
            )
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
        try:
            rows = parse_census_table(response.json())
        except UnexpectedPayloadError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if not rows:
            return SmokeResult(ok=False, status="FAILED", detail="ACS returned zero rows")
        return SmokeResult(ok=True, status="SUCCESS", detail="ACS reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        self._need_key()
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        rows = parse_census_table(response.json())
        if not rows:
            raise AdapterBlockedError(self.code, f"ACS returned zero rows {url}")
        row = rows[0]
        period_start = date(ACS_VINTAGE_YEAR - 4, 1, 1)
        period_end = date(ACS_VINTAGE_YEAR, 12, 31)
        vintage = f"acs5_{ACS_VINTAGE_YEAR}"
        for var, code, _unit, _desc in ACS_VARIABLES:
            raw = row.get(f"{var}E", "")
            moe_raw = row.get(f"{var}M", "")
            value = _decimal_or_none(raw)
            moe = _decimal_or_none(moe_raw)
            flag = None
            if value is None:
                flag = "SUPPRESSED"
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=row.get("NAME") or geo.names.get("county"),
                metric_code=code,
                period_start=period_start,
                period_end=period_end,
                value=value,
                moe=moe,
                vintage=vintage,
                retrieval_url=redact_secrets(url),
                quality_flag=flag,
            )


def _decimal_or_none(raw: str) -> Decimal | None:
    if raw in {"", "null", "None", "-999999999", "-666666666", "-555555555"}:
        return None
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
