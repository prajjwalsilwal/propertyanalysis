"""Adapters that are specified but not yet live-confirmed. They still smoke-test and never fabricate."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from typing import Literal

import httpx

from deal_engine.errors import AdapterBlockedError, CredentialRequiredError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _BlockedAdapter:
    code: str
    tier: Literal["A", "B", "C", "D"]
    source: SourceDef
    metrics: Sequence[MetricDef]
    supported_geo_types: frozenset[str]
    _reason: str
    _probe_url: str
    _env_var: str | None = None
    _signup: str | None = None
    _token: str = ""
    _client: httpx.AsyncClient

    async def smoke_test(self) -> SmokeResult:
        if self._env_var and not self._token:
            return SmokeResult(
                ok=False,
                status="BLOCKED_NEEDS_CREDENTIAL",
                detail=f"{self._env_var} missing; signup {self._signup}",
            )
        try:
            response = await request_with_retry(self._client, "GET", self._probe_url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(
                ok=False,
                status="BLOCKED",
                detail=f"HTTP {response.status_code} {self._probe_url}; {self._reason}",
                http_status=response.status_code,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="probe 200; fetch still blocked pending parser", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = geo
        _ = since
        if self._env_var and not self._token:
            assert self._signup is not None
            raise CredentialRequiredError(self.code, self._env_var, self._signup)
        raise AdapterBlockedError(self.code, self._reason)
        yield  # pragma: no cover


class CensusBpsAdapter(_BlockedAdapter):
    code = "census_bps"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county", "place"})
    source = SourceDef(
        code="census_bps",
        name="Census Building Permits Survey",
        tier="B",
        base_url="https://www2.census.gov",
        cadence="monthly",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="bps_mf_units", name="MF units permitted", unit="units", description="Building Permits Survey multifamily units."),
    )
    _reason = "BPS fixed-width parser not confirmed against a full annual county file in this run"
    _probe_url = "https://www2.census.gov/econ/bps/County/"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client


class BlsLausAdapter(_BlockedAdapter):
    code = "bls_laus"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="bls_laus",
        name="BLS Local Area Unemployment Statistics",
        tier="B",
        base_url="https://api.bls.gov",
        cadence="monthly",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="laus_unemp_rate", name="LAUS unemployment rate", unit="percent", description="County unemployment rate, not seasonally adjusted."),
    )
    _reason = "LAUS series map for Louisiana counties not wired; will not guess series IDs"
    _probe_url = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
    _env_var = None

    def __init__(self, client: httpx.AsyncClient, api_key: str = "") -> None:
        self._client = client
        self._token = api_key


class BeaRegionalAdapter(_BlockedAdapter):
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
        MetricDef(code="bea_personal_income", name="BEA personal income", unit="usd", description="BEA county personal income."),
    )
    _reason = "BEA_API_KEY required before a live table request"
    _probe_url = "https://apps.bea.gov/api/data"
    _env_var = "BEA_API_KEY"
    _signup = "https://apps.bea.gov/api/signup/"

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._token = api_key


class HudUspsVacancyAdapter(_BlockedAdapter):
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
        MetricDef(code="vacancy_usps_raw", name="USPS vacancy (raw)", unit="ratio", description="HUD aggregated USPS vacancy. Not estimated from ACS."),
    )
    _reason = "USPS vacancy dataset requires separate HUD USER access; not on the public FMR/IL token path"
    _probe_url = "https://www.huduser.gov/portal/datasets/usps.html"
    _env_var = "HUD_USER_TOKEN"
    _signup = "https://www.huduser.gov/hudapi/public/register"

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token


class HudLihtcAdapter(_BlockedAdapter):
    code = "hud_lihtc"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"block"})
    source = SourceDef(
        code="hud_lihtc",
        name="HUD LIHTC Database",
        tier="B",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="lihtc_property_count_3mi", name="LIHTC properties within 3 miles", unit="count", description="LIHTC properties whose point is within 3 miles."),
    )
    _reason = "LIHTC download URL not confirmed this run; distance join not wired"
    _probe_url = "https://www.huduser.gov/portal/datasets/lihtc.html"
    _env_var = "HUD_USER_TOKEN"
    _signup = "https://www.huduser.gov/hudapi/public/register"

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token


class FemaNriAdapter(_BlockedAdapter):
    code = "fema_nri"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county", "tract"})
    source = SourceDef(
        code="fema_nri",
        name="FEMA National Risk Index",
        tier="B",
        base_url="https://hazards.fema.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="nri_score", name="NRI risk score", unit="index", description="National Risk Index composite score for the county."),
    )
    _reason = "NRI county CSV zip URL not confirmed this run"
    _probe_url = "https://hazards.fema.gov/nri/data-resources"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client


class LehdLodesAdapter(_BlockedAdapter):
    code = "lehd_lodes"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"tract", "county"})
    source = SourceDef(
        code="lehd_lodes",
        name="LEHD LODES",
        tier="B",
        base_url="https://lehd.ces.census.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="lodes_jobs_at_work", name="LODES jobs at workplace", unit="jobs", description="WAC job counts for tracts in the county."),
    )
    _reason = "LODES8 Louisiana files are large; streaming county filter not wired this run"
    _probe_url = "https://lehd.ces.census.gov/data/lodes/LODES8/la/"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client


class IrsMigrationAdapter(_BlockedAdapter):
    code = "irs_migration"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="irs_migration",
        name="IRS SOI county migration",
        tier="B",
        base_url="https://www.irs.gov",
        cadence="annual",
        typical_lag_days=700,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="irs_inflow_agi", name="IRS inflow AGI", unit="usd", description="County-to-county inflow AGI, latest SOI year."),
    )
    _reason = "Latest SOI county migration CSV URL not confirmed this run"
    _probe_url = "https://www.irs.gov/statistics/soi-tax-stats-migration-data"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
