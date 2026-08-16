"""HUD Picture of Subsidized Households. Tract and county. No paid key; HUD USER token unused."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import (
    HUD_PICTURE_COUNTY_URL,
    HUD_PICTURE_TRACT_AKMN_URL,
    HUD_PICTURE_TRACT_MOWY_URL,
    HUD_PICTURE_YEAR,
)
from deal_engine.errors import AdapterBlockedError
from deal_engine.http_client import http_smoke, probe_url, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef
from deal_engine.xlsx import parse_xlsx_table

# Picture program codes: 1 = all HUD programs, 3 = Housing Choice Vouchers.
PROGRAM_ALL = "1"
PROGRAM_VOUCHER = "3"

_MN_AND_EARLIER = frozenset(
    {
        "01",
        "02",
        "04",
        "05",
        "06",
        "08",
        "09",
        "10",
        "11",
        "12",
        "13",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
    }
)


def tract_file_url(state_fips: str) -> str:
    if state_fips in _MN_AND_EARLIER:
        return HUD_PICTURE_TRACT_AKMN_URL
    return HUD_PICTURE_TRACT_MOWY_URL


class HudPictureSubsidizedAdapter:
    code = "hud_picture_subsidized"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"tract", "county"})
    source = SourceDef(
        code="hud_picture_subsidized",
        name="HUD Picture of Subsidized Households",
        tier="B",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="subsidized_units",
            name="HUD subsidized units",
            unit="units",
            description="Picture of Subsidized Households units available (all HUD programs).",
        ),
        MetricDef(
            code="voucher_units",
            name="Housing Choice Voucher units",
            unit="units",
            description="Picture HCV (program 3) units available.",
        ),
        MetricDef(
            code="avg_tenant_contribution",
            name="Average tenant contribution",
            unit="usd",
            description="Average family expenditure per month among HUD-assisted households.",
        ),
        MetricDef(
            code="avg_hud_payment",
            name="Average HUD payment",
            unit="usd",
            description="Average HUD expenditure per month among HUD-assisted households.",
        ),
        MetricDef(
            code="avg_household_income_subsidized",
            name="Average income of HUD-assisted households",
            unit="usd",
            description="Average household income of HUD-assisted households.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient, token: str = "") -> None:
        self._client = client
        _ = token

    async def smoke_test(self) -> SmokeResult:
        url = HUD_PICTURE_TRACT_AKMN_URL
        try:
            status, got_body = await probe_url(self._client, url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if status != 200 or not got_body:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"HUD Picture HTTP {status} at {url}",
                http_status=status,
            )
        return http_smoke(url, status, ok_detail="HUD Picture extract reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        tract_url = tract_file_url(geo.state)
        tract_rows = await self._load_rows(tract_url)
        county_rows = await self._load_rows(HUD_PICTURE_COUNTY_URL)
        period_start = date(HUD_PICTURE_YEAR, 1, 1)
        period_end = date(HUD_PICTURE_YEAR, 12, 31)
        vintage = f"picture_{HUD_PICTURE_YEAR}"
        wrote = 0
        if geo.tract:
            for obs in self._emit(tract_rows, "tract", geo.tract, tract_url, period_start, period_end, vintage, geo):
                wrote += 1
                yield obs
        for obs in self._emit(county_rows, "county", geo.county, HUD_PICTURE_COUNTY_URL, period_start, period_end, vintage, geo):
            wrote += 1
            yield obs
        if wrote == 0:
            raise AdapterBlockedError(
                self.code,
                f"HUD Picture had no tract {geo.tract} or county {geo.county} rows",
            )

    async def _load_rows(self, url: str) -> list[dict[str, str]]:
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        return _parse_picture_rows(response.content, url, self.code)

    def _emit(
        self,
        rows: list[dict[str, str]],
        geo_type: str,
        geo_code: str,
        url: str,
        period_start: date,
        period_end: date,
        vintage: str,
        geo: GeoKeySet,
    ) -> list[Observation]:
        wanted = geo_code
        all_hud = _row_for(rows, wanted, PROGRAM_ALL)
        voucher = _row_for(rows, wanted, PROGRAM_VOUCHER)
        out: list[Observation] = []
        if all_hud is None and voucher is None:
            return out
        mapping = (
            ("subsidized_units", all_hud, ("total_units", "number_reported", "units")),
            ("voucher_units", voucher, ("total_units", "number_reported", "units")),
            ("avg_tenant_contribution", all_hud, ("spending_per_month", "totha", "rent_per_month")),
            ("avg_hud_payment", all_hud, ("spending_per_month_2", "hud_exp", "spending_per_month2")),
            ("avg_household_income_subsidized", all_hud, ("hh_income", "hhinc", "income")),
        )
        for metric, row, keys in mapping:
            if row is None:
                continue
            amount = _first_number(row, keys)
            if amount is None:
                continue
            out.append(
                Observation(
                    geo_type=geo_type,
                    geo_code=geo_code,
                    geo_name=geo.names.get(geo_type),
                    metric_code=metric,
                    period_start=period_start,
                    period_end=period_end,
                    value=amount,
                    vintage=vintage,
                    retrieval_url=url,
                )
            )
        return out


def _parse_picture_rows(blob: bytes, url: str, adapter_code: str) -> list[dict[str, str]]:
    """Accept the live xlsx extracts or a zip/CSV fixture."""
    if blob[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                names = archive.namelist()
                csv_name = next((n for n in names if n.lower().endswith((".csv", ".txt", ".dat"))), None)
                if csv_name is not None:
                    raw = archive.read(csv_name).decode("utf-8", errors="replace")
                    reader = csv.DictReader(io.StringIO(raw))
                    return [{str(k).strip().lower(): (v or "").strip() for k, v in row.items()} for row in reader]
                if any(n.startswith("xl/worksheets/") for n in names):
                    rows = parse_xlsx_table(blob)
                    return [{str(k).strip().lower(): (v or "").strip() for k, v in row.items()} for row in rows]
        except zipfile.BadZipFile as exc:
            raise AdapterBlockedError(adapter_code, f"not a zip/xlsx: {url}") from exc
    raise AdapterBlockedError(adapter_code, f"HUD Picture payload was not zip or xlsx: {url}")


def _row_for(rows: list[dict[str, str]], geo_code: str, program: str) -> dict[str, str] | None:
    for row in rows:
        code = row.get("code") or row.get("tract") or row.get("geoid") or row.get("id") or ""
        digits = "".join(ch for ch in code if ch.isdigit())
        if digits != geo_code and code != geo_code:
            continue
        prog = row.get("program") or row.get("program_type") or PROGRAM_ALL
        if str(prog).split(".")[0] == program:
            return row
    return None


def _first_number(row: dict[str, str], keys: tuple[str, ...]) -> Decimal | None:
    for key in keys:
        raw = row.get(key)
        if not raw or raw in {"-1", "-4", "-5", "NA", "N/A"}:
            continue
        try:
            return Decimal(raw.replace(",", ""))
        except (InvalidOperation, ValueError):
            continue
    return None
