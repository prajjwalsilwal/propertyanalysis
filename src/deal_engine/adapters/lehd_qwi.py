"""LEHD Quarterly Workforce Indicators. County earnings and turnover, not LODES."""

from __future__ import annotations

import csv
import gzip
import os
import tempfile
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import QWI_COUNTY_FILE_TEMPLATE, QWI_LATEST_DIR, STATE_FIPS_TO_STUSAB
from deal_engine.errors import AdapterBlockedError
from deal_engine.http_client import http_smoke, probe_url, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class LehdQwiAdapter:
    code = "lehd_qwi"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="lehd_qwi",
        name="LEHD Quarterly Workforce Indicators",
        tier="B",
        base_url="https://lehd.ces.census.gov",
        cadence="quarterly",
        typical_lag_days=270,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="qwi_emp",
            name="QWI employment",
            unit="jobs",
            description="QWI Emp for all sex/age, all industries, county.",
        ),
        MetricDef(
            code="qwi_earn_s",
            name="QWI stable monthly earnings",
            unit="usd",
            description="QWI EarnS average monthly earnings of stable jobs.",
        ),
        MetricDef(
            code="qwi_turnover_s",
            name="QWI stable turnover",
            unit="ratio",
            description="QWI TurnOvrS stable-job turnover rate.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _file_url(self, state_fips: str) -> str:
        st = STATE_FIPS_TO_STUSAB.get(state_fips)
        if st is None:
            raise AdapterBlockedError(self.code, f"no QWI state abbreviation for FIPS {state_fips}")
        return f"{QWI_LATEST_DIR}/{st}/{QWI_COUNTY_FILE_TEMPLATE.format(st=st)}"

    async def smoke_test(self) -> SmokeResult:
        url = f"{QWI_LATEST_DIR}/la/"
        try:
            status, got_body = await probe_url(self._client, url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if status != 200 or not got_body:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"QWI latest_release HTTP {status} at {url}",
                http_status=status,
            )
        return http_smoke(url, status, ok_detail="QWI latest_release reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._file_url(geo.state)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(suffix=".csv.gz", delete=False) as tmp:
                tmp.write(response.content)
                tmp_path = tmp.name
            row = _latest_total_row(tmp_path, geo.county)
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
        if row is None:
            raise AdapterBlockedError(self.code, f"QWI county file had no totals for {geo.county}")
        year = int(row["year"])
        quarter = int(row["quarter"])
        period_start = date(year, (quarter - 1) * 3 + 1, 1)
        period_end = _quarter_end(year, quarter)
        vintage = f"{year}Q{quarter}"
        mapping = (
            ("qwi_emp", row.get("Emp")),
            ("qwi_earn_s", row.get("EarnS")),
            ("qwi_turnover_s", row.get("TurnOvrS")),
        )
        wrote = 0
        for metric, raw in mapping:
            value = _decimal(raw)
            if value is None:
                continue
            wrote += 1
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric,
                period_start=period_start,
                period_end=period_end,
                value=value,
                vintage=vintage,
                retrieval_url=url,
            )
        if wrote == 0:
            raise AdapterBlockedError(self.code, f"QWI totals for {geo.county} had no numeric Emp/EarnS/TurnOvrS")


def _latest_total_row(path: str, county: str) -> dict[str, str] | None:
    best: tuple[int, int, dict[str, str]] | None = None
    with gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if (row.get("geography") or "").strip() != county:
                continue
            if (row.get("sex") or "").strip() != "0":
                continue
            if (row.get("agegrp") or "").strip() != "A00":
                continue
            if (row.get("industry") or "").strip() not in {"00", "0"}:
                continue
            try:
                year = int(row.get("year") or "")
                quarter = int(row.get("quarter") or "")
            except ValueError:
                continue
            if best is None or (year, quarter) > (best[0], best[1]):
                best = (year, quarter, row)
    return None if best is None else best[2]


def _quarter_end(year: int, quarter: int) -> date:
    month = quarter * 3
    if month == 3:
        return date(year, 3, 31)
    if month == 6:
        return date(year, 6, 30)
    if month == 9:
        return date(year, 9, 30)
    return date(year, 12, 31)


def _decimal(raw: str | None) -> Decimal | None:
    if not raw or raw in {"NA", "N/A", "."}:
        return None
    try:
        return Decimal(raw.replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
