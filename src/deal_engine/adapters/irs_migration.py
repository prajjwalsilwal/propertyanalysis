"""IRS SOI county-to-county inflow and outflow. Net migration from US+foreign totals."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import (
    IRS_INFLOW_CSV_URL,
    IRS_INFLOW_PERIOD_END_YEAR,
    IRS_INFLOW_PERIOD_START_YEAR,
    IRS_OUTFLOW_CSV_URL,
    IRS_SOI_FILE_TAG,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

# FIPS 96/000 is the IRS total US+foreign aggregate, not a county.
IRS_TOTAL_STATE = "96"
IRS_TOTAL_COUNTY = "000"


class IrsMigrationAdapter:
    code = "irs_migration"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="irs_migration",
        name="IRS SOI county migration",
        tier="B",
        base_url="https://www.irs.gov",
        cadence="annual",
        typical_lag_days=700,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="irs_inflow_agi",
            name="IRS inflow AGI",
            unit="usd",
            description="County inflow AGI from the IRS US+foreign total origin row.",
        ),
        MetricDef(
            code="irs_inflow_returns",
            name="IRS inflow returns",
            unit="returns",
            description="County inflow tax returns from the IRS US+foreign total origin row.",
        ),
        MetricDef(
            code="irs_outflow_agi",
            name="IRS outflow AGI",
            unit="usd",
            description="County outflow AGI from the IRS US+foreign total destination row.",
        ),
        MetricDef(
            code="irs_outflow_returns",
            name="IRS outflow returns",
            unit="returns",
            description="County outflow tax returns from the IRS US+foreign total destination row.",
        ),
        MetricDef(
            code="net_migration_agi",
            name="Net migration AGI",
            unit="usd",
            description="Inflow AGI minus outflow AGI (US+foreign totals).",
        ),
        MetricDef(
            code="net_migration_returns",
            name="Net migration returns",
            unit="returns",
            description="Inflow returns minus outflow returns (US+foreign totals).",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", IRS_INFLOW_CSV_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(IRS_INFLOW_CSV_URL, response.status_code, ok_detail="IRS SOI inflow CSV reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        state_fips, county_fips = geo.county[:2], geo.county[2:]
        inflow_response = await request_with_retry(self._client, "GET", IRS_INFLOW_CSV_URL)
        if inflow_response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {inflow_response.status_code} {IRS_INFLOW_CSV_URL}")
        outflow_response = await request_with_retry(self._client, "GET", IRS_OUTFLOW_CSV_URL)
        if outflow_response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {outflow_response.status_code} {IRS_OUTFLOW_CSV_URL}")
        in_agi, in_returns = _total_flow(
            inflow_response.text,
            dest_state=state_fips,
            dest_county=county_fips,
            origin_state=IRS_TOTAL_STATE,
            origin_county=IRS_TOTAL_COUNTY,
            dest_keys=("y2_statefips", "y2_countyfips"),
            origin_keys=("y1_statefips", "y1_countyfips"),
            label="inflow",
        )
        out_agi, out_returns = _total_flow(
            outflow_response.text,
            dest_state=IRS_TOTAL_STATE,
            dest_county=IRS_TOTAL_COUNTY,
            origin_state=state_fips,
            origin_county=county_fips,
            dest_keys=("y2_statefips", "y2_countyfips"),
            origin_keys=("y1_statefips", "y1_countyfips"),
            label="outflow",
        )
        period_start = date(IRS_INFLOW_PERIOD_START_YEAR, 1, 1)
        period_end = date(IRS_INFLOW_PERIOD_END_YEAR, 12, 31)
        pairs = (
            ("irs_inflow_agi", in_agi, IRS_INFLOW_CSV_URL),
            ("irs_inflow_returns", in_returns, IRS_INFLOW_CSV_URL),
            ("irs_outflow_agi", out_agi, IRS_OUTFLOW_CSV_URL),
            ("irs_outflow_returns", out_returns, IRS_OUTFLOW_CSV_URL),
            ("net_migration_agi", in_agi - out_agi, IRS_INFLOW_CSV_URL),
            ("net_migration_returns", in_returns - out_returns, IRS_INFLOW_CSV_URL),
        )
        for metric_code, value, url in pairs:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric_code,
                period_start=period_start,
                period_end=period_end,
                value=value,
                vintage=IRS_SOI_FILE_TAG,
                retrieval_url=url,
            )


def _total_flow(
    text: str,
    *,
    dest_state: str,
    dest_county: str,
    origin_state: str,
    origin_county: str,
    dest_keys: tuple[str, str],
    origin_keys: tuple[str, str],
    label: str,
) -> tuple[Decimal, Decimal]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise UnexpectedPayloadError(f"IRS {label} CSV missing header")
    required = {dest_keys[0], dest_keys[1], origin_keys[0], origin_keys[1], "n1", "agi"}
    missing = required.difference(reader.fieldnames)
    if missing:
        raise UnexpectedPayloadError(f"IRS {label} CSV missing columns {sorted(missing)}")
    for raw in reader:
        if raw[dest_keys[0]].strip().zfill(2) != dest_state:
            continue
        if raw[dest_keys[1]].strip().zfill(3) != dest_county:
            continue
        if raw[origin_keys[0]].strip().zfill(2) != origin_state:
            continue
        if raw[origin_keys[1]].strip().zfill(3) != origin_county:
            continue
        try:
            agi = Decimal(raw["agi"].strip())
            returns = Decimal(raw["n1"].strip())
        except (InvalidOperation, ValueError) as exc:
            raise UnexpectedPayloadError(f"IRS {label} total row was non-numeric: {raw}") from exc
        return agi, returns
    raise AdapterBlockedError(
        "irs_migration",
        f"IRS {label} CSV had no US+foreign total row for {origin_state}{origin_county}->{dest_state}{dest_county}",
    )
