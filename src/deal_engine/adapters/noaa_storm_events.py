"""NOAA Storm Events details files, last 20 years, county filter."""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import re
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urljoin

import httpx

from deal_engine.constants import (
    NOAA_DAMAGE_BILLION,
    NOAA_DAMAGE_MILLION,
    NOAA_DAMAGE_THOUSAND,
    NOAA_DOWNLOAD_CONCURRENCY,
    NOAA_STORM_EVENTS_INDEX_URL,
    NOAA_STORM_YEARS,
    STATE_FIPS_TO_STUSAB,
)
from deal_engine.errors import AdapterBlockedError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

_DETAILS_RE = re.compile(r"StormEvents_details-ftp_v1\.0_d(20[0-9]{2})_c([0-9]+)\.csv\.gz")


class NoaaStormEventsAdapter:
    code = "noaa_storm_events"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="noaa_storm_events",
        name="NOAA Storm Events",
        tier="B",
        base_url="https://www.ncei.noaa.gov",
        cadence="monthly",
        typical_lag_days=60,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="noaa_storm_event_count",
            name="NOAA storm event count",
            unit="count",
            description="Storm Events details rows for the county in the last 20 years.",
        ),
        MetricDef(
            code="noaa_damage_property_usd",
            name="NOAA storm property damage",
            unit="usd",
            description="Sum of DAMAGE_PROPERTY for the county in the last 20 years.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", NOAA_STORM_EVENTS_INDEX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return http_smoke(
                NOAA_STORM_EVENTS_INDEX_URL,
                response.status_code,
                ok_detail="NOAA Storm Events index reachable",
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="NOAA Storm Events index reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        index = await request_with_retry(self._client, "GET", NOAA_STORM_EVENTS_INDEX_URL)
        if index.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {index.status_code} {NOAA_STORM_EVENTS_INDEX_URL}")
        files = _latest_details_by_year(index.text)
        end_year = date.today().year
        start_year = end_year - NOAA_STORM_YEARS + 1
        state_name = _state_name(geo.state)
        county_padded = geo.county[-3:]
        semaphore = asyncio.Semaphore(NOAA_DOWNLOAD_CONCURRENCY)

        async def _year_file(year: int) -> tuple[int, Decimal, bool]:
            stamp = files.get(str(year))
            if stamp is None:
                return 0, Decimal("0"), False
            filename = f"StormEvents_details-ftp_v1.0_d{year}_c{stamp}.csv.gz"
            url = urljoin(NOAA_STORM_EVENTS_INDEX_URL, filename)
            async with semaphore:
                response = await request_with_retry(self._client, "GET", url)
            if response.status_code != 200 or not response.content:
                return 0, Decimal("0"), False
            count, damage = _scan_gzip(response.content, state_name, county_padded)
            return count, damage, True

        results = await asyncio.gather(*[_year_file(year) for year in range(start_year, end_year + 1)])
        event_count = sum(item[0] for item in results)
        damage = sum((item[1] for item in results), Decimal("0"))
        used = sum(1 for item in results if item[2])
        if used == 0:
            raise AdapterBlockedError(self.code, "NOAA Storm Events index listed no details files in the 20-year window")
        today = date.today()
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="noaa_storm_event_count",
            period_start=date(start_year, 1, 1),
            period_end=today,
            value=Decimal(event_count),
            vintage="noaa_storm_events",
            retrieval_url=NOAA_STORM_EVENTS_INDEX_URL,
        )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="noaa_damage_property_usd",
            period_start=date(start_year, 1, 1),
            period_end=today,
            value=damage,
            vintage="noaa_storm_events",
            retrieval_url=NOAA_STORM_EVENTS_INDEX_URL,
        )


def _scan_gzip(blob: bytes, state_name: str, county_padded: str) -> tuple[int, Decimal]:
    handle = gzip.GzipFile(fileobj=io.BytesIO(blob))
    text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace", newline="")
    reader = csv.reader(text)
    try:
        header = next(reader)
    except StopIteration:
        return 0, Decimal("0")
    lowered = [col.strip().upper() for col in header]
    try:
        state_idx = lowered.index("STATE")
        cz_idx = lowered.index("CZ_FIPS")
        damage_idx = lowered.index("DAMAGE_PROPERTY")
    except ValueError:
        return 0, Decimal("0")
    count = 0
    damage = Decimal("0")
    for values in reader:
        if len(values) <= max(state_idx, cz_idx, damage_idx):
            continue
        if values[state_idx].strip().upper() != state_name:
            continue
        cz = "".join(ch for ch in values[cz_idx] if ch.isdigit())
        if cz.zfill(3) != county_padded:
            continue
        count += 1
        damage += _damage_usd(values[damage_idx])
    return count, damage


def _latest_details_by_year(index_html: str) -> dict[str, str]:
    latest: dict[str, str] = {}
    for year, stamp in _DETAILS_RE.findall(index_html):
        latest[year] = max(latest.get(year, ""), stamp)
    return latest


def _state_name(state_fips: str) -> str:
    abbr = STATE_FIPS_TO_STUSAB.get(state_fips, "la").upper()
    names = {"LA": "LOUISIANA", "TX": "TEXAS", "MS": "MISSISSIPPI", "AR": "ARKANSAS"}
    return names.get(abbr, abbr)


def _damage_usd(raw: str) -> Decimal:
    text = raw.strip().upper().replace(",", "")
    if not text or text in {"0", "0.00"}:
        return Decimal("0")
    multiplier = Decimal("1")
    if text.endswith("K"):
        multiplier = Decimal(NOAA_DAMAGE_THOUSAND)
        text = text[:-1]
    elif text.endswith("M"):
        multiplier = Decimal(NOAA_DAMAGE_MILLION)
        text = text[:-1]
    elif text.endswith("B"):
        multiplier = Decimal(NOAA_DAMAGE_BILLION)
        text = text[:-1]
    try:
        return Decimal(text) * multiplier
    except (InvalidOperation, ValueError):
        return Decimal("0")
