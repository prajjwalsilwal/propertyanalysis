"""OpenFEMA disaster declarations plus PA/HA dollars. A PA 400 does not zero declarations."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from deal_engine.constants import (
    FEMA_DECLARATIONS_URL,
    FEMA_HA_OWNERS_URL,
    FEMA_PA_PROJECTS_URL,
    OPENFEMA_PAGE_SIZE,
)
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class FemaDisastersAdapter:
    code = "fema_disasters"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="fema_disasters",
        name="OpenFEMA disaster declarations",
        tier="B",
        base_url="https://www.fema.gov",
        cadence="monthly",
        typical_lag_days=30,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="fema_disaster_count", name="FEMA disaster declarations", unit="count", description="OpenFEMA DisasterDeclarationsSummaries rows for the county."),
        MetricDef(code="fema_ia_declared_count", name="FEMA IA declarations", unit="count", description="Declarations with IA or IH flagged."),
        MetricDef(code="fema_pa_declared_count", name="FEMA PA declarations", unit="count", description="Declarations with PA flagged."),
        MetricDef(code="fema_pa_federal_obligated", name="FEMA PA federal obligated", unit="usd", description="Sum of Public Assistance federalShareObligated."),
        MetricDef(code="fema_ha_approved_amount", name="FEMA housing assistance approved", unit="usd", description="Sum of Housing Assistance Owners totalApprovedIhpAmount."),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        url = f"{FEMA_DECLARATIONS_URL}?$top=1"
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="OpenFEMA declarations reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        state = geo.state
        county3 = geo.county[-3:]
        decl_url = (
            f"{FEMA_DECLARATIONS_URL}?"
            + urlencode(
                {
                    "$filter": f"fipsStateCode eq '{state}' and fipsCountyCode eq '{county3}'",
                    "$top": str(OPENFEMA_PAGE_SIZE),
                }
            )
        )
        response = await request_with_retry(self._client, "GET", decl_url)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {decl_url}")
        rows = _entity_rows(response.json(), "DisasterDeclarationsSummaries")
        ia = sum(1 for row in rows if _flag(row.get("iaProgramDeclared")) or _flag(row.get("ihProgramDeclared")))
        pa = sum(1 for row in rows if _flag(row.get("paProgramDeclared")))
        today = date.today()
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="fema_disaster_count",
            period_start=today,
            period_end=today,
            value=Decimal(len(rows)),
            vintage="openfema",
            retrieval_url=decl_url,
        )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="fema_ia_declared_count",
            period_start=today,
            period_end=today,
            value=Decimal(ia),
            vintage="openfema",
            retrieval_url=decl_url,
        )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="fema_pa_declared_count",
            period_start=today,
            period_end=today,
            value=Decimal(pa),
            vintage="openfema",
            retrieval_url=decl_url,
        )
        pa_url = (
            f"{FEMA_PA_PROJECTS_URL}?"
            + urlencode(
                {
                    "$filter": f"stateNumberCode eq '{state}' and countyCode eq '{county3}'",
                    "$select": "federalShareObligated,countyCode,stateNumberCode",
                    "$top": str(OPENFEMA_PAGE_SIZE),
                }
            )
        )
        pa_response = await request_with_retry(self._client, "GET", pa_url)
        if pa_response.status_code == 200:
            pa_rows = _entity_rows(pa_response.json(), "PublicAssistanceFundedProjectsDetails")
            obligated = sum(
                (_decimal(row.get("federalShareObligated")) or Decimal("0") for row in pa_rows),
                Decimal("0"),
            )
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="fema_pa_federal_obligated",
                period_start=today,
                period_end=today,
                value=obligated,
                vintage="openfema",
                retrieval_url=pa_url,
            )
        ha_name = (geo.names.get("county") or "").replace(" Parish", "").strip()
        if ha_name:
            ha_url = (
                f"{FEMA_HA_OWNERS_URL}?"
                + urlencode(
                    {
                        "$filter": f"contains(county,'{ha_name}')",
                        "$top": str(OPENFEMA_PAGE_SIZE),
                    }
                )
            )
            ha_response = await request_with_retry(self._client, "GET", ha_url)
            if ha_response.status_code == 200:
                ha_rows = _entity_rows(ha_response.json(), "HousingAssistanceOwners")
                approved = sum(
                    (_decimal(row.get("totalApprovedIhpAmount")) or Decimal("0") for row in ha_rows),
                    Decimal("0"),
                )
                yield Observation(
                    geo_type="county",
                    geo_code=geo.county,
                    geo_name=geo.names.get("county"),
                    metric_code="fema_ha_approved_amount",
                    period_start=today,
                    period_end=today,
                    value=approved,
                    vintage="openfema",
                    retrieval_url=ha_url,
                )


def _entity_rows(payload: object, entity: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise UnexpectedPayloadError("OpenFEMA payload was not an object")
    rows = payload.get(entity) or payload.get("items")
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise UnexpectedPayloadError("OpenFEMA items were not a list")
    return [row for row in rows if isinstance(row, dict)]


def _flag(raw: object) -> bool:
    return str(raw).strip().lower() in {"true", "1", "t", "yes"}


def _decimal(raw: object) -> Decimal | None:
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None
