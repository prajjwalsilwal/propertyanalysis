"""FRED series for rates and regional CPI. No invented fills when a series 404s."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.errors import AdapterBlockedError, CredentialRequiredError
from deal_engine.http_client import http_smoke, probe_url, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

FRED_OBS_URL = "https://api.stlouisfed.org/fred/series/observations"

# Public FRED series used for debt / insurance-utility context.
SERIES: tuple[tuple[str, str, str], ...] = (
    ("SOFR", "fred_sofr", "SOFR overnight rate"),
    ("DGS10", "fred_dgs10", "10-year Treasury constant maturity"),
    ("OBMMIC30YF", "fred_freddie_mf_rate", "Freddie Mac 30Y fixed multifamily rate"),
    ("CUUR0300SA0", "fred_cpi_south", "CPI all items, South region"),
)


class FredAdapter:
    code = "fred"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"nation", "region"})
    source = SourceDef(
        code="fred",
        name="Federal Reserve Economic Data",
        tier="B",
        base_url="https://api.stlouisfed.org",
        cadence="daily",
        typical_lag_days=2,
    )
    metrics: Sequence[MetricDef] = tuple(
        MetricDef(code=code, name=name, unit="ratio" if "cpi" not in code else "index", description=name)
        for _sid, code, name in SERIES
    )

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key.strip()

    async def smoke_test(self) -> SmokeResult:
        if not self._api_key:
            return SmokeResult(
                ok=False,
                status="BLOCKED_CONFIG",
                detail="FRED_API_KEY missing",
            )
        url = f"{FRED_OBS_URL}?series_id=DGS10&api_key={self._api_key}&file_type=json&sort_order=desc&limit=1"
        try:
            status, got_body = await probe_url(self._client, url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if status == 404:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"FRED series 404 at {url}",
                http_status=404,
            )
        if status != 200 or not got_body:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"FRED HTTP {status}",
                http_status=status,
            )
        return http_smoke(url, status, ok_detail="FRED reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = geo, since
        if not self._api_key:
            raise CredentialRequiredError(self.code, "FRED_API_KEY")
        wrote = 0
        for series_id, metric, _name in SERIES:
            obs = await self._latest(series_id, metric)
            if obs is None:
                continue
            wrote += 1
            yield obs
        if wrote == 0:
            raise AdapterBlockedError(self.code, "no FRED observations returned")

    async def _latest(self, series_id: str, metric: str) -> Observation | None:
        url = (
            f"{FRED_OBS_URL}?series_id={series_id}&api_key={self._api_key}"
            f"&file_type=json&sort_order=desc&limit=12"
        )
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code == 404:
            raise AdapterBlockedError(self.code, f"FRED series {series_id} 404")
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {series_id}")
        payload = response.json()
        rows = payload.get("observations") or []
        for row in rows:
            raw = str(row.get("value") or "").strip()
            if raw in {"", "."}:
                continue
            try:
                value = Decimal(raw)
            except InvalidOperation:
                continue
            # FRED rates are percent; store as decimal ratio except CPI index.
            if metric != "fred_cpi_south":
                value = value / Decimal("100")
            as_of = date.fromisoformat(str(row["date"]))
            geo_type = "region" if metric == "fred_cpi_south" else "nation"
            geo_code = "south" if metric == "fred_cpi_south" else "US"
            return Observation(
                geo_type=geo_type,
                geo_code=geo_code,
                metric_code=metric,
                period_start=as_of,
                period_end=as_of,
                value=value,
                vintage=f"fred:{series_id}",
                retrieval_url=url.split("&api_key=")[0],
                value_text=series_id,
            )
        return None
