"""Adapters that are specified but blocked by missing credentials or access, not unfinished parsers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from typing import Literal

import httpx

from deal_engine.errors import AdapterBlockedError, CredentialRequiredError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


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

    async def smoke_test(self) -> SmokeResult:
        if not self._token:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail="BEA_API_KEY missing; signup https://apps.bea.gov/api/signup/",
            )
        url = "https://apps.bea.gov/api/data"
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="BEA API reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = geo
        _ = since
        if not self._token:
            raise CredentialRequiredError(
                self.code,
                "BEA_API_KEY",
                "https://apps.bea.gov/api/signup/",
            )
        raise AdapterBlockedError(
            self.code,
            "BEA county personal income table is not confirmed for this run; not fabricating",
        )
        yield  # pragma: no cover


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
        return SmokeResult(
            ok=False,
            status="BLOCKED_EXTERNAL",
            detail=(
                "USPS vacancy is a separate HUD USER dataset, not on the public FMR/IL token path; "
                "not filled from ACS vacancy"
            ),
        )

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = geo
        _ = since
        raise CredentialRequiredError(
            self.code,
            "HUD_USER_TOKEN",
            "https://www.huduser.gov/hudapi/public/register",
        )
        yield  # pragma: no cover
