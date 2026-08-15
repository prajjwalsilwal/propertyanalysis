"""Census Population Estimates Program. Requires CENSUS_API_KEY."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urlencode

import httpx

from deal_engine.adapters.census_table import parse_census_table
from deal_engine.constants import PEP_VINTAGE_YEAR
from deal_engine.errors import AdapterBlockedError, CredentialRequiredError
from deal_engine.http_client import redact_secrets, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

CENSUS_SIGNUP = "https://api.census.gov/data/key_signup.html"


class CensusPEPAdapter:
    code = "census_pep"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="census_pep",
        name="Census Population Estimates",
        tier="A",
        base_url="https://api.census.gov",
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
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key

    def _url(self, county_fips: str) -> str:
        state, county = county_fips[:2], county_fips[2:]
        params = {
            "get": "NAME,POP",
            "for": f"county:{county}",
            "in": f"state:{state}",
            "key": self._api_key,
        }
        return f"https://api.census.gov/data/{PEP_VINTAGE_YEAR}/pep/population?{urlencode(params)}"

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
        rows = parse_census_table(response.json())
        if not rows:
            return SmokeResult(ok=False, status="FAILED", detail="PEP returned zero rows")
        return SmokeResult(ok=True, status="SUCCESS", detail="PEP reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if not self._api_key:
            raise CredentialRequiredError(self.code, "CENSUS_API_KEY", CENSUS_SIGNUP)
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        rows = parse_census_table(response.json())
        if not rows:
            raise AdapterBlockedError(self.code, f"PEP returned zero rows {url}")
        row = rows[0]
        raw = row.get("POP", "")
        try:
            value: Decimal | None = Decimal(raw)
        except (InvalidOperation, ValueError):
            value = None
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=row.get("NAME") or geo.names.get("county"),
            metric_code="pep_population",
            period_start=date(PEP_VINTAGE_YEAR, 1, 1),
            period_end=date(PEP_VINTAGE_YEAR, 12, 31),
            value=value,
            vintage=str(PEP_VINTAGE_YEAR),
            retrieval_url=redact_secrets(url),
            quality_flag=None if value is not None else "SUPPRESSED",
        )
