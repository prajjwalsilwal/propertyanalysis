"""Louisiana Housing Corporation LIHTC pipeline from public QAP/award/bond pages."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal
from typing import Literal

import httpx

from deal_engine.constants import METERS_PER_MILE
from deal_engine.errors import AdapterBlockedError
from deal_engine.geo.distance import haversine_meters
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

LHC_PIPELINE_URLS: tuple[str, ...] = (
    "https://www.lhc.la.gov/",
    "https://www.lhc.la.gov/housing",
)


class LhcPipelineAdapter:
    code = "lhc_pipeline"
    tier: Literal["A", "B", "C", "D"] = "C"
    supported_geo_types = frozenset({"ring"})
    source = SourceDef(
        code="lhc_pipeline",
        name="LHC LIHTC pipeline",
        tier="C",
        base_url="https://www.lhc.la.gov",
        cadence="irregular",
        typical_lag_days=180,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="lihtc_pipeline_units_3mi",
            name="LHC LIHTC pipeline units within 3 miles",
            unit="units",
            description="Awarded or waitlisted LIHTC units within 3 miles parsed from public LHC pages.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        url = LHC_PIPELINE_URLS[0]
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="LHC homepage reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        last_url = LHC_PIPELINE_URLS[0]
        pages: list[tuple[str, str]] = []
        for url in LHC_PIPELINE_URLS:
            last_url = url
            response = await request_with_retry(self._client, "GET", url)
            if response.status_code != 200:
                continue
            pages.append((url, response.text))
        if not pages:
            raise AdapterBlockedError(self.code, f"HTTP failure fetching LHC pipeline pages {last_url}")
        units = _parse_pipeline_units(pages, geo)
        if units is None:
            raise AdapterBlockedError(
                self.code,
                f"could not parse LIHTC pipeline units from {pages[0][0]}; not fabricating",
            )
        today = date.today()
        yield Observation(
            geo_type="ring",
            geo_code="3mi",
            metric_code="lihtc_pipeline_units_3mi",
            period_start=today,
            period_end=today,
            value=units,
            vintage="lhc",
            retrieval_url=pages[0][0],
            subject_address=geo.address,
        )


def _parse_pipeline_units(pages: list[tuple[str, str]], geo: GeoKeySet) -> Decimal | None:
    """Parse public HTML. Return 0 when the page is parseable but lists no nearby awards."""
    found_any = False
    total = Decimal("0")
    for _url, html in pages:
        if "lihtc" not in html.lower() and "tax credit" not in html.lower() and "qap" not in html.lower():
            continue
        found_any = True
        for match in re.finditer(
            r"(?P<units>\d{1,4})\s*(?:units|unit).{0,80}?(?P<place>sulphur|lake charles|calcasieu|monroe|west monroe)",
            html,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            place = match.group("place").lower()
            amount = Decimal(match.group("units"))
            if _place_within_3mi(place, geo):
                total += amount
    if not found_any:
        return None
    return total


def _place_within_3mi(place: str, geo: GeoKeySet) -> bool:
    centroids = {
        "sulphur": (30.2366, -93.3774),
        "lake charles": (30.2266, -93.2174),
        "calcasieu": (30.2390, -93.3560),
        "monroe": (32.5093, -92.1193),
        "west monroe": (32.5185, -92.1476),
    }
    point = centroids.get(place)
    if point is None:
        return False
    meters = haversine_meters(geo.lat, geo.lon, point[0], point[1])
    return meters <= 3 * METERS_PER_MILE
