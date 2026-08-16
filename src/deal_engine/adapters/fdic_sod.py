"""FDIC Summary of Deposits, branch deposits in the subject county."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import FDIC_SOD_PAGE_SIZE, FDIC_SOD_URL, FDIC_SOD_YEAR
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _SodRow(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: dict[str, Any]


class _SodPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: list[_SodRow] | None = None
    meta: dict[str, Any] | None = None


class FdicSodAdapter:
    code = "fdic_sod"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="fdic_sod",
        name="FDIC Summary of Deposits",
        tier="B",
        base_url="https://api.fdic.gov",
        cadence="annual",
        typical_lag_days=180,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="fdic_branch_count",
            name="FDIC insured branches",
            unit="count",
            description="Count of SOD branch records in the county (STCNTYBR).",
        ),
        MetricDef(
            code="fdic_deposits_usd",
            name="FDIC branch deposits",
            unit="usd",
            description="Sum of SOD DEPSUMBR for branches in the county, thousands of dollars as published.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, county: str, *, offset: int = 0) -> str:
        query = urlencode(
            {
                "filters": f"STCNTYBR:{county} AND YEAR:{FDIC_SOD_YEAR}",
                "fields": "NAMEFULL,DEPSUMBR,CITYBR,YEAR,STCNTYBR",
                "limit": str(FDIC_SOD_PAGE_SIZE),
                "offset": str(offset),
            }
        )
        return f"{FDIC_SOD_URL}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = self._url("22019")
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="FDIC SOD reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        rows: list[dict[str, Any]] = []
        offset = 0
        first_url = self._url(geo.county)
        while True:
            url = self._url(geo.county, offset=offset)
            try:
                response = await request_with_retry(self._client, "GET", url)
            except httpx.HTTPError as exc:
                raise AdapterBlockedError(self.code, str(exc)) from exc
            if response.status_code != 200:
                raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
            try:
                body: Any = response.json()
            except ValueError as exc:
                raise AdapterBlockedError(self.code, f"non-JSON SOD response HTTP {response.status_code}") from exc
            try:
                payload = _SodPayload.model_validate(body)
            except ValidationError as exc:
                raise UnexpectedPayloadError(str(exc)) from exc
            batch = [item.data for item in (payload.data or [])]
            rows.extend(batch)
            total = 0
            if isinstance(payload.meta, dict):
                try:
                    total = int(payload.meta.get("total") or 0)
                except (TypeError, ValueError):
                    total = 0
            if not batch or len(rows) >= total or len(batch) < FDIC_SOD_PAGE_SIZE:
                break
            offset += FDIC_SOD_PAGE_SIZE
        if not rows:
            raise AdapterBlockedError(
                self.code, f"SOD had no STCNTYBR={geo.county} YEAR={FDIC_SOD_YEAR} rows"
            )
        deposits = Decimal("0")
        for row in rows:
            value = _decimal(row.get("DEPSUMBR"))
            if value is not None:
                deposits += value
        period_start = date(FDIC_SOD_YEAR, 6, 30)
        period_end = date(FDIC_SOD_YEAR, 6, 30)
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="fdic_branch_count",
            period_start=period_start,
            period_end=period_end,
            value=Decimal(len(rows)),
            vintage=str(FDIC_SOD_YEAR),
            retrieval_url=first_url,
        )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="fdic_deposits_usd",
            period_start=period_start,
            period_end=period_end,
            value=deposits,
            vintage=str(FDIC_SOD_YEAR),
            retrieval_url=first_url,
        )


def _decimal(raw: object) -> Decimal | None:
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
