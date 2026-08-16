"""HMDA originated loan volume via the FFIEC Data Browser aggregations API."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import HMDA_ACTION_ORIGINATED, HMDA_AGGREGATIONS_URL, HMDA_YEAR
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class _HmdaAgg(BaseModel):
    model_config = ConfigDict(extra="ignore")
    count: int | float | str | None = None
    sum: int | float | str | None = None


class _HmdaPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    aggregations: list[_HmdaAgg]


class HmdaAdapter:
    code = "hmda"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="hmda",
        name="HMDA originated loan volume",
        tier="B",
        base_url="https://ffiec.cfpb.gov",
        cadence="annual",
        typical_lag_days=180,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="hmda_originations",
            name="HMDA originated loans",
            unit="count",
            description="HMDA Data Browser originated (action taken 1) loan count for the county.",
        ),
        MetricDef(
            code="hmda_origination_dollars",
            name="HMDA originated dollars",
            unit="usd",
            description="HMDA Data Browser originated loan dollar volume. Not a denial rate.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _url(self, county: str) -> str:
        query = urlencode(
            {"years": str(HMDA_YEAR), "counties": county, "actions_taken": HMDA_ACTION_ORIGINATED}
        )
        return f"{HMDA_AGGREGATIONS_URL}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = self._url("22019")
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="HMDA aggregations reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        url = self._url(geo.county)
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            body: Any = response.json()
        except ValueError as exc:
            raise AdapterBlockedError(self.code, f"non-JSON HMDA response HTTP {response.status_code}") from exc
        try:
            payload = _HmdaPayload.model_validate(body)
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if not payload.aggregations:
            raise AdapterBlockedError(self.code, f"HMDA aggregations empty for {geo.county} {HMDA_YEAR}")
        row = payload.aggregations[0]
        count = _decimal(row.count)
        dollars = _decimal(row.sum)
        if count is None and dollars is None:
            raise AdapterBlockedError(self.code, f"HMDA aggregations had no count/sum for {geo.county}")
        period_start = date(HMDA_YEAR, 1, 1)
        period_end = date(HMDA_YEAR, 12, 31)
        if count is not None:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="hmda_originations",
                period_start=period_start,
                period_end=period_end,
                value=count,
                vintage=str(HMDA_YEAR),
                retrieval_url=url,
            )
        if dollars is not None:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="hmda_origination_dollars",
                period_start=period_start,
                period_end=period_end,
                value=dollars,
                vintage=str(HMDA_YEAR),
                retrieval_url=url,
            )


def _decimal(raw: object) -> Decimal | None:
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None
