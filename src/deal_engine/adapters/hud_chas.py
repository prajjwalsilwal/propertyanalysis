"""HUD CHAS 2018-2022 tract tables. Cost burden corroboration only."""

from __future__ import annotations

import csv
import io
import os
import tempfile
import zipfile
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import (
    HUD_CHAS_PERIOD_END_YEAR,
    HUD_CHAS_PERIOD_START_YEAR,
    HUD_CHAS_TRACT_ZIP_URL,
    HUD_CHAS_VINTAGE,
)
from deal_engine.errors import AdapterBlockedError
from deal_engine.http_client import http_smoke, probe_url, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

# Table 8 dictionary 2018-2022: renter occupied, income <= 30% HAMFI.
CHAS_ELI_RENTER_UNIVERSE = "t8_est69"
CHAS_ELI_RENTER_BURDEN_30_50 = "t8_est73"
CHAS_ELI_RENTER_BURDEN_GT50 = "t8_est76"


class HudChasAdapter:
    code = "hud_chas"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"tract"})
    source = SourceDef(
        code="hud_chas",
        name="HUD CHAS 2018-2022",
        tier="B",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="chas_renter_eli_burden_gt30",
            name="CHAS ELI renter cost burden >30%",
            unit="ratio",
            description="Share of extremely low-income renter households paying more than 30% of income.",
        ),
        MetricDef(
            code="chas_renter_eli_burden_gt50",
            name="CHAS ELI renter cost burden >50%",
            unit="ratio",
            description="Share of extremely low-income renter households paying more than 50% of income.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            status, got_body = await probe_url(self._client, HUD_CHAS_TRACT_ZIP_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if status != 200 or not got_body:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"CHAS tract zip HTTP {status} at {HUD_CHAS_TRACT_ZIP_URL}",
                http_status=status,
            )
        return http_smoke(HUD_CHAS_TRACT_ZIP_URL, status, ok_detail="CHAS tract zip reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if not geo.tract:
            raise AdapterBlockedError(self.code, "CHAS requires a census tract GEOID")
        try:
            response = await request_with_retry(self._client, "GET", HUD_CHAS_TRACT_ZIP_URL)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(
                self.code, f"HTTP {response.status_code} {HUD_CHAS_TRACT_ZIP_URL}"
            )
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
                tmp.write(response.content)
                tmp_path = tmp.name
            row = _table8_row(tmp_path, geo.tract)
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
        if row is None:
            raise AdapterBlockedError(self.code, f"CHAS Table 8 had no tract {geo.tract}")
        universe = _decimal(row.get(CHAS_ELI_RENTER_UNIVERSE))
        burden_30_50 = _decimal(row.get(CHAS_ELI_RENTER_BURDEN_30_50))
        burden_50 = _decimal(row.get(CHAS_ELI_RENTER_BURDEN_GT50))
        if universe is None or universe <= 0:
            raise AdapterBlockedError(self.code, f"CHAS ELI renter universe missing for {geo.tract}")
        gt30 = None
        if burden_30_50 is not None and burden_50 is not None:
            gt30 = (burden_30_50 + burden_50) / universe
        elif burden_50 is not None:
            gt30 = burden_50 / universe
        period_start = date(HUD_CHAS_PERIOD_START_YEAR, 1, 1)
        period_end = date(HUD_CHAS_PERIOD_END_YEAR, 12, 31)
        if gt30 is not None:
            yield Observation(
                geo_type="tract",
                geo_code=geo.tract,
                geo_name=geo.names.get("tract"),
                metric_code="chas_renter_eli_burden_gt30",
                period_start=period_start,
                period_end=period_end,
                value=gt30,
                vintage=HUD_CHAS_VINTAGE,
                retrieval_url=HUD_CHAS_TRACT_ZIP_URL,
            )
        if burden_50 is not None:
            yield Observation(
                geo_type="tract",
                geo_code=geo.tract,
                geo_name=geo.names.get("tract"),
                metric_code="chas_renter_eli_burden_gt50",
                period_start=period_start,
                period_end=period_end,
                value=burden_50 / universe,
                vintage=HUD_CHAS_VINTAGE,
                retrieval_url=HUD_CHAS_TRACT_ZIP_URL,
            )


def _table8_row(source: bytes | str, tract: str) -> dict[str, str] | None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source)
    except zipfile.BadZipFile as exc:
        raise AdapterBlockedError("hud_chas", f"CHAS payload is not a zip: {exc}") from exc
    with archive:
        name = next(
            (n for n in archive.namelist() if n.lower().replace("\\", "/").endswith("table8.csv")),
            None,
        )
        if name is None:
            raise AdapterBlockedError("hud_chas", f"CHAS zip had no Table8.csv: {archive.namelist()[:12]}")
        with archive.open(name) as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace", newline="")
            reader = csv.reader(text)
            try:
                header = next(reader)
            except StopIteration:
                return None
            lowered = [col.strip().lower() for col in header]
            try:
                geoid_idx = lowered.index("geoid")
            except ValueError:
                raise AdapterBlockedError("hud_chas", f"CHAS Table8 missing geoid column: {header[:12]}") from None
            for values in reader:
                if len(values) <= geoid_idx:
                    continue
                if _tract_geoid(values[geoid_idx]) != tract:
                    continue
                return {
                    lowered[i]: values[i].strip()
                    for i in range(min(len(lowered), len(values)))
                    if lowered[i]
                }
    return None


def _tract_geoid(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) >= 11:
        return digits[-11:]
    return digits


def _decimal(raw: str | None) -> Decimal | None:
    if not raw or raw in {"NA", "N/A", "."}:
        return None
    try:
        return Decimal(raw.replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
