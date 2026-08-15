"""HUD USER Fair Market Rents and Income Limits. Token required."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.errors import AdapterBlockedError, CredentialRequiredError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

HUD_SIGNUP = "https://www.huduser.gov/hudapi/public/register"
HUD_FMR = "https://www.huduser.gov/hudapi/public/fmr/data"
HUD_IL = "https://www.huduser.gov/hudapi/public/il/data"


class _HudEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: dict[str, Any]


def _need_token(code: str, token: str) -> None:
    if not token:
        raise CredentialRequiredError(code, "HUD_USER_TOKEN", HUD_SIGNUP)


class HudFmrAdapter:
    code = "hud_fmr"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="hud_fmr",
        name="HUD Fair Market Rents",
        tier="A",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="fmr_0br", name="FMR efficiency", unit="usd", description="HUD Fair Market Rent, 0-bedroom."),
        MetricDef(code="fmr_1br", name="FMR 1-bedroom", unit="usd", description="HUD Fair Market Rent, 1-bedroom."),
        MetricDef(code="fmr_2br", name="FMR 2-bedroom", unit="usd", description="HUD Fair Market Rent, 2-bedroom."),
        MetricDef(code="fmr_3br", name="FMR 3-bedroom", unit="usd", description="HUD Fair Market Rent, 3-bedroom."),
        MetricDef(code="fmr_4br", name="FMR 4-bedroom", unit="usd", description="HUD Fair Market Rent, 4-bedroom."),
    )

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _url(self, county_fips: str) -> str:
        return f"{HUD_FMR}/{county_fips}"

    async def smoke_test(self) -> SmokeResult:
        if not self._token:
            return SmokeResult(ok=False, status="BLOCKED_NEEDS_CREDENTIAL", detail=f"HUD_USER_TOKEN missing; signup {HUD_SIGNUP}")
        url = self._url("11001")
        try:
            response = await request_with_retry(self._client, "GET", url, headers=self._headers())
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(ok=False, status="BLOCKED", detail=f"HTTP {response.status_code} {url}", http_status=response.status_code)
        return SmokeResult(ok=True, status="SUCCESS", detail="HUD FMR reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        _need_token(self.code, self._token)
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url, headers=self._headers())
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            envelope = _HudEnvelope.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        basic = envelope.data.get("basicdata")
        if not isinstance(basic, dict):
            basic = envelope.data
        mapping = {
            "Efficiency": "fmr_0br",
            "One-Bedroom": "fmr_1br",
            "Two-Bedroom": "fmr_2br",
            "Three-Bedroom": "fmr_3br",
            "Four-Bedroom": "fmr_4br",
        }
        year_raw = basic.get("year") or basic.get("Year")
        try:
            year = int(str(year_raw))
        except (TypeError, ValueError):
            year = date.today().year
        yielded = 0
        for hud_key, metric_code in mapping.items():
            raw = basic.get(hud_key)
            if raw is None:
                continue
            try:
                value = Decimal(str(raw))
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"non-numeric FMR {hud_key}: {raw!r}") from exc
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric_code,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=str(year),
                retrieval_url=url,
            )
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"HUD FMR payload had no bedroom rents {url}")


class HudIlAdapter:
    code = "hud_il"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="hud_il",
        name="HUD Income Limits",
        tier="A",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="il_median_family", name="HUD median family income", unit="usd", description="HUD median family income for the area."),
        MetricDef(code="il_50pct_4person", name="HUD 50% AMI 4-person", unit="usd", description="Very low income limit, 4-person household."),
    )

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _url(self, county_fips: str) -> str:
        return f"{HUD_IL}/{county_fips}"

    async def smoke_test(self) -> SmokeResult:
        if not self._token:
            return SmokeResult(ok=False, status="BLOCKED_NEEDS_CREDENTIAL", detail=f"HUD_USER_TOKEN missing; signup {HUD_SIGNUP}")
        url = self._url("11001")
        try:
            response = await request_with_retry(self._client, "GET", url, headers=self._headers())
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(ok=False, status="BLOCKED", detail=f"HTTP {response.status_code} {url}", http_status=response.status_code)
        return SmokeResult(ok=True, status="SUCCESS", detail="HUD IL reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        _need_token(self.code, self._token)
        url = self._url(geo.county)
        response = await request_with_retry(self._client, "GET", url, headers=self._headers())
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            envelope = _HudEnvelope.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        data = envelope.data
        year_raw = data.get("year") or data.get("Year")
        try:
            year = int(str(year_raw))
        except (TypeError, ValueError):
            year = date.today().year
        pairs = (
            ("median_income", "il_median_family"),
            ("very_low", "il_50pct_4person"),
            ("il50_p4", "il_50pct_4person"),
        )
        yielded = 0
        seen: set[str] = set()
        for key, metric_code in pairs:
            if metric_code in seen:
                continue
            raw = data.get(key)
            if raw is None and isinstance(data.get("veryLow"), dict):
                raw = data["veryLow"].get("il50_p4")
            if raw is None:
                continue
            try:
                value = Decimal(str(raw))
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"non-numeric IL {key}: {raw!r}") from exc
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric_code,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=str(year),
                retrieval_url=url,
            )
            seen.add(metric_code)
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"HUD IL payload had no income limits {url}")
