"""Adapters that are specified but blocked by missing credentials or access, not unfinished parsers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from deal_engine.constants import API_SMOKE_COUNTY_FIPS
from deal_engine.errors import AdapterBlockedError, CredentialRequiredError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

BEA_SIGNUP = "https://apps.bea.gov/api/signup/"
BEA_DATA_URL = "https://apps.bea.gov/api/data"
HUD_SIGNUP = "https://www.huduser.gov/hudapi/public/register"
HUD_USPS_URL = "https://www.huduser.gov/hudapi/public/usps"


class BeaRegionalAdapter:
    code = "bea_regional"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="bea_regional",
        name="BEA Regional",
        tier="B",
        base_url="https://apps.bea.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="bea_personal_income",
            name="BEA personal income",
            unit="usd",
            description="BEA county personal income.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._token = api_key

    def _url(self, county_fips: str) -> str:
        query = urlencode(
            {
                "UserID": self._token,
                "method": "GetData",
                "datasetname": "Regional",
                "TableName": "CAINC1",
                "LineCode": "1",
                "GeoFips": county_fips,
                "Year": "LAST5",
                "ResultFormat": "json",
            }
        )
        return f"{BEA_DATA_URL}?{query}"

    async def smoke_test(self) -> SmokeResult:
        if not self._token:
            return SmokeResult(
                ok=False,
                status="BLOCKED_CONFIG",
                detail=f"BEA_API_KEY missing; signup {BEA_SIGNUP}",
            )
        url = BEA_DATA_URL
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="BEA API reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if not self._token:
            raise CredentialRequiredError(self.code, "BEA_API_KEY", BEA_SIGNUP)
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        payload = response.json()
        rows = _bea_data_rows(payload)
        if not rows:
            raise AdapterBlockedError(self.code, f"BEA payload had no CAINC1 personal income rows {url}")
        latest = max(rows, key=lambda row: str(row.get("TimePeriod") or ""))
        raw = str(latest.get("DataValue") or "").replace(",", "")
        try:
            value = Decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"non-numeric BEA personal income: {raw!r}") from exc
        year_raw = str(latest.get("TimePeriod") or date.today().year)
        try:
            year = int(year_raw)
        except ValueError:
            year = date.today().year
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="bea_personal_income",
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=value,
            vintage=str(year),
            retrieval_url=url.split("UserID=")[0] + "UserID=REDACTED",
        )


class HudUspsVacancyAdapter:
    code = "hud_usps_vacancy"
    tier: Literal["A", "B", "C", "D"] = "C"
    supported_geo_types = frozenset({"county", "tract"})
    source = SourceDef(
        code="hud_usps_vacancy",
        name="HUD USPS Address Vacancy",
        tier="C",
        base_url="https://www.huduser.gov",
        cadence="quarterly",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="vacancy_usps_raw",
            name="USPS vacancy (raw)",
            unit="ratio",
            description="HUD aggregated USPS vacancy. Not estimated from ACS.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token

    async def smoke_test(self) -> SmokeResult:
        if not self._token:
            return SmokeResult(
                ok=False,
                status="BLOCKED_CONFIG",
                detail=f"HUD_USER_TOKEN missing; signup {HUD_SIGNUP}; USPS vacancy is not filled from ACS",
            )
        url = f"{HUD_USPS_URL}?type=3&query={API_SMOKE_COUNTY_FIPS}"
        try:
            response = await request_with_retry(
                self._client, "GET", url, headers={"Authorization": f"Bearer {self._token}"}
            )
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=(
                    f"HUD USPS vacancy HTTP {response.status_code} {url}; "
                    "token scope cannot reach this dataset — not filled from ACS"
                ),
                http_status=response.status_code,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="HUD USPS vacancy reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if not self._token:
            raise CredentialRequiredError(self.code, "HUD_USER_TOKEN", HUD_SIGNUP)
        url = f"{HUD_USPS_URL}?type=3&query={geo.county}"
        response = await request_with_retry(
            self._client, "GET", url, headers={"Authorization": f"Bearer {self._token}"}
        )
        if response.status_code != 200:
            raise AdapterBlockedError(
                self.code,
                f"HUD USPS vacancy HTTP {response.status_code} {url}; "
                "token scope cannot reach this dataset — not filled from ACS",
            )
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise AdapterBlockedError(self.code, f"HUD USPS vacancy payload had no data object {url}")
        raw = data.get("totalVacancyRate") or data.get("vacancyRate") or data.get("vac")
        if raw is None:
            raise AdapterBlockedError(
                self.code,
                f"HUD USPS vacancy payload missing vacancy rate {url}; not filled from ACS",
            )
        try:
            value = Decimal(str(raw))
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"non-numeric USPS vacancy: {raw!r}") from exc
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="vacancy_usps_raw",
            period_start=date.today().replace(month=1, day=1),
            period_end=date.today(),
            value=value,
            vintage=str(date.today().year),
            retrieval_url=url,
        )


def _bea_data_rows(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    envelope = payload.get("BEAAPI")
    if not isinstance(envelope, dict):
        return []
    results = envelope.get("Results")
    if isinstance(results, list) and results:
        results = results[0]
    if not isinstance(results, dict):
        return []
    error = results.get("Error")
    if error:
        return []
    data = results.get("Data")
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]
