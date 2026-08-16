"""USDA RD Section 515/514 active multifamily properties."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urljoin

import httpx

from deal_engine.constants import (
    METERS_PER_MILE,
    RING_RADIUS_MILES,
    USDA_515_INDEX_URL,
    USDA_515_XLSX_FALLBACK_URL,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.geo.distance import haversine_meters
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef
from deal_engine.xlsx import KeepRow, parse_xlsx_table


class UsdaRd515Adapter:
    code = "usda_rd_515"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"ring", "county"})
    source = SourceDef(
        code="usda_rd_515",
        name="USDA RD Section 515",
        tier="B",
        base_url="https://www.sc.egov.usda.gov",
        cadence="semiannual",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="usda_515_properties",
            name="USDA 515 properties",
            unit="count",
            description="Active USDA RD Section 515 properties (514 farm-labor rows excluded).",
        ),
        MetricDef(
            code="usda_515_units",
            name="USDA 515 units",
            unit="units",
            description="Sum of Project_Size for those properties.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", USDA_515_INDEX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return http_smoke(USDA_515_INDEX_URL, response.status_code, ok_detail="USDA 515 index reachable")
        return SmokeResult(ok=True, status="SUCCESS", detail="USDA 515 index reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        xlsx_url = await self._resolve_xlsx_url()
        try:
            response = await request_with_retry(self._client, "GET", xlsx_url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(
                self.code, f"HTTP {response.status_code} {xlsx_url} (index {USDA_515_INDEX_URL})"
            )
        try:
            rows = parse_xlsx_table(response.content, keep=_keep_county_515(geo.county))
        except UnexpectedPayloadError as exc:
            raise AdapterBlockedError(self.code, f"{xlsx_url}: {exc}") from exc
        properties: list[dict[str, Any]] = []
        for row in rows:
            normalized = _normalize(row)
            if normalized is not None:
                properties.append(normalized)
        in_ring = [
            row
            for row in properties
            if row["lat"] is not None
            and row["lon"] is not None
            and haversine_meters(geo.lat, geo.lon, float(row["lat"]), float(row["lon"]))
            <= RING_RADIUS_MILES * METERS_PER_MILE
        ]
        today = date.today()
        for obs in _geo_observations(
            properties,
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            today=today,
            url=xlsx_url,
            subject_address=None,
        ):
            yield obs
        for obs in _geo_observations(
            in_ring,
            geo_type="ring",
            geo_code="3mi",
            geo_name="3-mile ring",
            today=today,
            url=xlsx_url,
            subject_address=geo.address,
        ):
            yield obs

    async def _resolve_xlsx_url(self) -> str:
        try:
            response = await request_with_retry(self._client, "GET", USDA_515_INDEX_URL)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {USDA_515_INDEX_URL}")
        hrefs = re.findall(r'href=["\']([^"\']+)["\']', response.text, flags=re.I)
        picked = _first_active_projects_href(hrefs)
        if picked is None:
            return USDA_515_XLSX_FALLBACK_URL
        return urljoin(USDA_515_INDEX_URL, picked)


def _first_active_projects_href(hrefs: list[str]) -> str | None:
    for href in hrefs:
        lower = href.lower()
        if "active_projects" not in lower or not lower.endswith(".xlsx"):
            continue
        if "transfer" in lower or "tenant" in lower:
            continue
        return href
    return None


def _keep_county_515(county: str) -> KeepRow:
    wanted = "".join(ch for ch in county if ch.isdigit())

    def keep(row: dict[str, str]) -> bool:
        keys = {str(k).strip().lower(): (v or "").strip() for k, v in row.items()}
        labor = keys.get("labor_housing_type") or ""
        if labor in {"1", "2"}:
            return False
        digits = "".join(ch for ch in (keys.get("state_county_fips_code") or "") if ch.isdigit())
        return digits == wanted or digits[-5:] == wanted[-5:]

    return keep


def _normalize(row: dict[str, str]) -> dict[str, Any] | None:
    keys = {str(k).strip().lower(): (v or "").strip() for k, v in row.items()}
    lat = _float(keys.get("latitude"))
    lon = _float(keys.get("longitude"))
    units = _int(keys.get("project_size") or "0")
    return {"lat": lat, "lon": lon, "units": units}


def _geo_observations(
    rows: list[dict[str, Any]],
    *,
    geo_type: str,
    geo_code: str,
    geo_name: str | None,
    today: date,
    url: str,
    subject_address: str | None,
) -> list[Observation]:
    units = sum(int(row["units"]) for row in rows)
    return [
        Observation(
            geo_type=geo_type,
            geo_code=geo_code,
            geo_name=geo_name,
            metric_code="usda_515_properties",
            period_start=today,
            period_end=today,
            value=Decimal(len(rows)),
            vintage="usda_rd_515",
            retrieval_url=url,
            subject_address=subject_address,
        ),
        Observation(
            geo_type=geo_type,
            geo_code=geo_code,
            geo_name=geo_name,
            metric_code="usda_515_units",
            period_start=today,
            period_end=today,
            value=Decimal(units),
            vintage="usda_rd_515",
            retrieval_url=url,
            subject_address=subject_address,
        ),
    ]


def _float(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _int(raw: str) -> int:
    try:
        return int(Decimal(raw.replace(",", "")))
    except (InvalidOperation, ValueError):
        return 0
