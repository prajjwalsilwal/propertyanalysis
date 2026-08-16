"""Zillow Research ZORI/ZHVI ZIP indexes. Never copy county into a missing ZIP cell."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import (
    ZILLOW_SPARKLINE_MONTHS,
    ZILLOW_ZHVI_ZIP_CSV_URL,
    ZILLOW_ZORI_ZIP_CSV_URL,
)
from deal_engine.errors import AdapterBlockedError
from deal_engine.http_client import http_smoke, probe_url, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class ZillowResearchAdapter:
    code = "zillow_research"
    tier: Literal["A", "B", "C", "D"] = "C"
    supported_geo_types = frozenset({"zcta"})
    source = SourceDef(
        code="zillow_research",
        name="Zillow Research ZIP indexes",
        tier="C",
        base_url="https://files.zillowstatic.com",
        cadence="monthly",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="zori_index",
            name="Zillow Observed Rent Index",
            unit="index",
            description="Zillow rent index (not a rent roll).",
        ),
        MetricDef(
            code="zhvi_index",
            name="Zillow Home Value Index",
            unit="index",
            description="Zillow home-value index (not a sale).",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            status, got_body = await probe_url(self._client, ZILLOW_ZORI_ZIP_CSV_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if status != 200 or not got_body:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"ZORI ZIP CSV HTTP {status} at {ZILLOW_ZORI_ZIP_CSV_URL}",
                http_status=status,
            )
        return http_smoke(ZILLOW_ZORI_ZIP_CSV_URL, status, ok_detail="Zillow ZORI CSV reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        zip_code = (geo.zcta or "").strip()
        if not zip_code:
            raise AdapterBlockedError(self.code, "Zillow indexes require a ZIP / ZCTA; not filled from county")
        zori = await self._zip_series(ZILLOW_ZORI_ZIP_CSV_URL, zip_code, "zori_index")
        zhvi = await self._zip_series(ZILLOW_ZHVI_ZIP_CSV_URL, zip_code, "zhvi_index")
        wrote = 0
        for obs in zori:
            wrote += 1
            yield obs
        for obs in zhvi:
            wrote += 1
            yield obs
        if wrote == 0:
            raise AdapterBlockedError(
                self.code,
                f"ZIP {zip_code} not on Zillow Research publication list",
            )

    async def _zip_series(self, url: str, zip_code: str, metric: str) -> list[Observation]:
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        row = _row_for_zip(response.text, zip_code)
        if row is None:
            return []
        points = _month_points(row)
        if not points:
            return []
        keep = points[-ZILLOW_SPARKLINE_MONTHS :]
        out: list[Observation] = []
        for period, value in keep:
            out.append(
                Observation(
                    geo_type="zcta",
                    geo_code=zip_code,
                    metric_code=metric,
                    period_start=period.replace(day=1),
                    period_end=period,
                    value=value,
                    vintage="zillow_research",
                    retrieval_url=url,
                )
            )
        return out


def _row_for_zip(text: str, zip_code: str) -> dict[str, str] | None:
    wanted = zip_code.zfill(5)
    stream = io.StringIO(text)
    header_line = stream.readline()
    if not header_line:
        return None
    fieldnames = next(csv.reader([header_line]), [])
    try:
        region_idx = next(i for i, name in enumerate(fieldnames) if name.strip() == "RegionName")
    except StopIteration:
        return None
    for values in csv.reader(stream):
        if len(values) <= region_idx:
            continue
        name = values[region_idx].strip().zfill(5)
        if name == wanted:
            return {
                fieldnames[i]: values[i].strip()
                for i in range(min(len(fieldnames), len(values)))
                if fieldnames[i]
            }
    return None


def _month_points(row: dict[str, str]) -> list[tuple[date, Decimal]]:
    out: list[tuple[date, Decimal]] = []
    for key, raw in row.items():
        if not key or not raw:
            continue
        period = _parse_month(key)
        if period is None:
            continue
        try:
            value = Decimal(raw.replace(",", ""))
        except (InvalidOperation, ValueError):
            continue
        out.append((period, value))
    out.sort(key=lambda item: item[0])
    return out


def _parse_month(raw: str) -> date | None:
    text = raw.strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None
