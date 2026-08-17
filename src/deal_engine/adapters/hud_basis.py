"""HUD QCT/DDA, Treasury Opportunity Zones, and SAFMR. No county FMR fallback into SAFMR."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import (
    HUD_DDA_FY_YEAR,
    HUD_FMR_FY_YEAR,
    HUD_QCT_FY_YEAR,
    TREASURY_OZ_END_YEAR,
    TREASURY_OZ_START_YEAR,
)
from deal_engine.errors import AdapterBlockedError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef
from deal_engine.xlsx import parse_xlsx_table

QCT_XLSX_URL = f"https://www.huduser.gov/portal/datasets/qct/FY{HUD_QCT_FY_YEAR}_QCT.xlsx"
DDA_XLSX_URL = f"https://www.huduser.gov/portal/datasets/qct/FY{HUD_DDA_FY_YEAR}_DDA.xlsx"
OZ_CSV_URL = "https://www.cdfifund.gov/sites/cdfi/files/documents/designated-qozs.csv"
SAFMR_XLSX_URL = "https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs.xlsx"

# Upstream HUD/CDFI hosts return empty 202 CDN interstitials or 404 as of this date.
# Keep probing the published URLs so recovery is automatic; surface a dated BLOCKED_EXTERNAL until then.
_BASIS_BLOCKED_CONFIRMED = "2026-08-16"


def _workbook_reachable(response: httpx.Response) -> bool:
    if response.status_code != 200:
        return False
    content_type = (response.headers.get("content-type") or "").lower()
    if "html" in content_type:
        return False
    return len(response.content) > 0


def _basis_blocked(detail: str, *, http_status: int | None = None) -> SmokeResult:
    return SmokeResult(
        ok=False,
        status="BLOCKED_EXTERNAL",
        detail=f"{detail} (confirmed {_BASIS_BLOCKED_CONFIRMED})",
        http_status=http_status,
    )


class HudQctAdapter:
    code = "hud_qct"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"tract"})
    source = SourceDef(
        code="hud_qct",
        name="HUD Qualified Census Tracts",
        tier="B",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=180,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="hud_qct", name="HUD QCT flag", unit="bool", description="1 if the tract is a Qualified Census Tract."),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", QCT_XLSX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if _workbook_reachable(response):
            return SmokeResult(ok=True, status="SUCCESS", detail="HUD QCT workbook reachable", http_status=200)
        return _basis_blocked(
            f"HUD QCT workbook unavailable at {QCT_XLSX_URL} "
            f"(HTTP {response.status_code}, empty/CDN interstitial or moved)",
            http_status=response.status_code,
        )

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if not geo.tract:
            raise AdapterBlockedError(self.code, "tract is required for QCT")
        response = await request_with_retry(self._client, "GET", QCT_XLSX_URL)
        if not _workbook_reachable(response):
            raise AdapterBlockedError(
                self.code,
                f"HUD QCT workbook unavailable at {QCT_XLSX_URL} "
                f"(HTTP {response.status_code}; confirmed {_BASIS_BLOCKED_CONFIRMED})",
            )
        flag = _tract_flag(parse_xlsx_table(response.content), geo.tract)
        yield Observation(
            geo_type="tract",
            geo_code=geo.tract,
            metric_code="hud_qct",
            period_start=date(HUD_QCT_FY_YEAR, 1, 1),
            period_end=date(HUD_QCT_FY_YEAR, 12, 31),
            value=Decimal("1") if flag else Decimal("0"),
            vintage=f"fy{HUD_QCT_FY_YEAR}",
            retrieval_url=QCT_XLSX_URL,
        )


class HudDdaAdapter:
    code = "hud_dda"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"tract", "county", "zcta"})
    source = SourceDef(
        code="hud_dda",
        name="HUD Difficult Development Areas",
        tier="B",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=180,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="hud_dda", name="HUD DDA flag", unit="bool", description="1 if the geography is a Difficult Development Area."),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", DDA_XLSX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if _workbook_reachable(response):
            return SmokeResult(ok=True, status="SUCCESS", detail="HUD DDA workbook reachable", http_status=200)
        return _basis_blocked(
            f"HUD DDA workbook unavailable at {DDA_XLSX_URL} "
            f"(HTTP {response.status_code}, empty/CDN interstitial or moved)",
            http_status=response.status_code,
        )

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        response = await request_with_retry(self._client, "GET", DDA_XLSX_URL)
        if not _workbook_reachable(response):
            raise AdapterBlockedError(
                self.code,
                f"HUD DDA workbook unavailable at {DDA_XLSX_URL} "
                f"(HTTP {response.status_code}; confirmed {_BASIS_BLOCKED_CONFIRMED})",
            )
        key = geo.zcta or geo.county
        flag = _any_flag(parse_xlsx_table(response.content), (geo.tract, geo.county, geo.zcta))
        yield Observation(
            geo_type="county" if not geo.tract else "tract",
            geo_code=geo.tract or key or geo.county,
            metric_code="hud_dda",
            period_start=date(HUD_DDA_FY_YEAR, 1, 1),
            period_end=date(HUD_DDA_FY_YEAR, 12, 31),
            value=Decimal("1") if flag else Decimal("0"),
            vintage=f"fy{HUD_DDA_FY_YEAR}",
            retrieval_url=DDA_XLSX_URL,
        )


class TreasuryOzAdapter:
    code = "treasury_oz"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"tract"})
    source = SourceDef(
        code="treasury_oz",
        name="Treasury Opportunity Zones",
        tier="B",
        base_url="https://www.cdfifund.gov",
        cadence="static",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="opportunity_zone", name="Opportunity Zone flag", unit="bool", description="1 if the tract is a designated QOZ."),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", OZ_CSV_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code == 200 and "html" not in (response.headers.get("content-type") or "").lower():
            return SmokeResult(ok=True, status="SUCCESS", detail="Treasury OZ CSV reachable", http_status=200)
        return _basis_blocked(
            f"Treasury Opportunity Zone CSV unavailable at {OZ_CSV_URL} "
            f"(HTTP {response.status_code}; CDFI relocated or dropped the public CSV)",
            http_status=response.status_code,
        )

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if not geo.tract:
            raise AdapterBlockedError(self.code, "tract is required for Opportunity Zones")
        response = await request_with_retry(self._client, "GET", OZ_CSV_URL)
        if response.status_code != 200 or "html" in (response.headers.get("content-type") or "").lower():
            raise AdapterBlockedError(
                self.code,
                f"Treasury Opportunity Zone CSV unavailable at {OZ_CSV_URL} "
                f"(HTTP {response.status_code}; confirmed {_BASIS_BLOCKED_CONFIRMED})",
            )
        text = response.text
        flag = geo.tract in text or geo.tract.replace(".", "") in text
        yield Observation(
            geo_type="tract",
            geo_code=geo.tract,
            metric_code="opportunity_zone",
            period_start=date(TREASURY_OZ_START_YEAR, 1, 1),
            period_end=date(TREASURY_OZ_END_YEAR, 12, 31),
            value=Decimal("1") if flag else Decimal("0"),
            vintage="cdfi",
            retrieval_url=OZ_CSV_URL,
        )


class HudSafmrAdapter:
    code = "hud_safmr"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"zcta"})
    source = SourceDef(
        code="hud_safmr",
        name="HUD Small Area Fair Market Rents",
        tier="A",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="hud_safmr_2br",
            name="HUD SAFMR 2-bedroom",
            unit="usd",
            description="Small Area FMR at ZIP. Never filled from county FMR.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", SAFMR_XLSX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(SAFMR_XLSX_URL, response.status_code, ok_detail="HUD SAFMR workbook reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        zip_code = geo.zcta
        if not zip_code:
            raise AdapterBlockedError(self.code, "ZIP is required for SAFMR; county FMR is not a substitute")
        response = await request_with_retry(self._client, "GET", SAFMR_XLSX_URL)
        if response.status_code != 200:
            raise AdapterBlockedError(
                self.code,
                f"HTTP {response.status_code} {SAFMR_XLSX_URL}; Lake Charles SAFMR unpublished — not filled from county FMR",
            )
        records = parse_xlsx_table(response.content)
        match = _safmr_row(records, zip_code)
        if match is None:
            raise AdapterBlockedError(
                self.code,
                f"ZIP {zip_code} is not on HUD's SAFMR publication list {SAFMR_XLSX_URL}; "
                "not filled from county FMR",
            )
        raw = match.get("safmr_2br") or match.get("fmr_2") or match.get("Two-Bedroom") or match.get("safmr2br")
        if raw in (None, ""):
            raise AdapterBlockedError(self.code, f"SAFMR row for {zip_code} missing 2BR rent; not filled from county FMR")
        try:
            value = Decimal(str(raw).replace(",", ""))
        except (InvalidOperation, ValueError) as exc:
            raise AdapterBlockedError(self.code, f"non-numeric SAFMR 2BR {raw!r}") from exc
        yield Observation(
            geo_type="zcta",
            geo_code=zip_code,
            metric_code="hud_safmr_2br",
            period_start=date(HUD_FMR_FY_YEAR, 1, 1),
            period_end=date(HUD_FMR_FY_YEAR, 12, 31),
            value=value,
            vintage=f"fy{HUD_FMR_FY_YEAR}",
            retrieval_url=SAFMR_XLSX_URL,
        )


def _norm(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _tract_flag(records: list[dict[str, str]], tract: str) -> bool:
    wanted = _norm(tract)
    for row in records:
        blob = _norm("".join(row.values()))
        if wanted in blob:
            return True
    return False


def _any_flag(records: list[dict[str, str]], keys: tuple[str | None, ...]) -> bool:
    for key in keys:
        if key and _tract_flag(records, key):
            return True
    return False


def _safmr_row(records: list[dict[str, str]], zip_code: str) -> dict[str, str] | None:
    wanted = _norm(zip_code)
    for row in records:
        for value in row.values():
            if _norm(value) == wanted:
                return row
    return None
