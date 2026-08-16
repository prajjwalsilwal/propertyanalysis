"""OpenFEMA NFIP claims and policies. No key. County required; tract if present."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from deal_engine.constants import OPENFEMA_PAGE_SIZE
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

CLAIMS_URL = "https://www.fema.gov/api/open/v2/FimaNfipClaims"
POLICIES_URL = "https://www.fema.gov/api/open/v2/FimaNfipPolicies"


class FemaNfipAdapter:
    code = "fema_nfip"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"county", "state"})
    source = SourceDef(
        code="fema_nfip",
        name="OpenFEMA NFIP",
        tier="B",
        base_url="https://www.fema.gov",
        cadence="monthly",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="nfip_claims_count", name="NFIP claims count", unit="count", description="OpenFEMA NFIP claims."),
        MetricDef(code="nfip_total_paid", name="NFIP total paid", unit="usd", description="Sum of NFIP building+contents paid."),
        MetricDef(code="nfip_avg_claim", name="NFIP average claim", unit="usd", description="Mean NFIP paid claim."),
        MetricDef(
            code="nfip_policies_in_force",
            name="NFIP policies in force",
            unit="count",
            description="OpenFEMA NFIP policies.",
        ),
        MetricDef(
            code="nfip_claims_per_100_policies",
            name="NFIP claims per 100 policies",
            unit="ratio",
            description="Claims divided by policies times 100.",
        ),
        MetricDef(
            code="nfip_repetitive_loss_count",
            name="NFIP repetitive loss count",
            unit="count",
            description="Claims flagged as repetitive loss.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def _claims_url(self, state: str, county_fips: str, *, skip: int = 0) -> str:
        filt = f"state eq '{state}' and countyCode eq '{county_fips}'"
        query = urlencode(
            {
                "$filter": filt,
                "$select": "amountPaidOnBuildingClaim,amountPaidOnContentsClaim,censusTract,repetitiveLossNumber,countyCode",
                "$top": str(OPENFEMA_PAGE_SIZE),
                "$skip": str(skip),
            }
        )
        return f"{CLAIMS_URL}?{query}"

    def _policies_url(self, county_fips: str) -> str:
        # countyCode is 5-digit FIPS. Combining propertyState with the 5-digit code 503'd live.
        filt = f"countyCode eq '{county_fips}'"
        query = urlencode({"$filter": filt, "$top": "1", "$count": "true"})
        return f"{POLICIES_URL}?{query}"

    async def smoke_test(self) -> SmokeResult:
        url = f"{CLAIMS_URL}?$top=1"
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        return http_smoke(url, response.status_code, ok_detail="OpenFEMA NFIP claims reachable")

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        state = _state_abbr(geo)
        county_fips = geo.county
        claims_url = self._claims_url(state, county_fips)
        claims: list[dict[str, Any]] = []
        skip = 0
        while True:
            page_url = self._claims_url(state, county_fips, skip=skip)
            response = await request_with_retry(self._client, "GET", page_url)
            if response.status_code != 200:
                raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {page_url}")
            page = _odata_rows(response.json())
            claims.extend(page)
            if len(page) < OPENFEMA_PAGE_SIZE:
                break
            skip += OPENFEMA_PAGE_SIZE
        paid_amounts: list[Decimal] = []
        repetitive = 0
        tract_counts: dict[str, int] = {}
        for row in claims:
            paid = _paid(row)
            if paid is not None:
                paid_amounts.append(paid)
            if row.get("repetitiveLossNumber") not in (None, "", 0, "0"):
                repetitive += 1
            tract = row.get("censusTract")
            if tract:
                tract_counts[str(tract)] = tract_counts.get(str(tract), 0) + 1
        count = len(claims)
        total = sum(paid_amounts, Decimal("0"))
        avg = (total / Decimal(len(paid_amounts))) if paid_amounts else None
        today = date.today()
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nfip_claims_count",
            period_start=today,
            period_end=today,
            value=Decimal(count),
            vintage="openfema",
            retrieval_url=claims_url,
        )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nfip_total_paid",
            period_start=today,
            period_end=today,
            value=total,
            vintage="openfema",
            retrieval_url=claims_url,
        )
        if avg is not None:
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="nfip_avg_claim",
                period_start=today,
                period_end=today,
                value=avg.quantize(Decimal("1")),
                vintage="openfema",
                retrieval_url=claims_url,
            )
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nfip_repetitive_loss_count",
            period_start=today,
            period_end=today,
            value=Decimal(repetitive),
            vintage="openfema",
            retrieval_url=claims_url,
        )
        if geo.tract and geo.tract in tract_counts:
            yield Observation(
                geo_type="tract",
                geo_code=geo.tract,
                geo_name=geo.names.get("tract"),
                metric_code="nfip_claims_count",
                period_start=today,
                period_end=today,
                value=Decimal(tract_counts[geo.tract]),
                vintage="openfema",
                retrieval_url=claims_url,
                subject_address=geo.address,
            )
        policies_url = self._policies_url(county_fips)
        policies_response = await request_with_retry(self._client, "GET", policies_url)
        if policies_response.status_code != 200:
            return
        payload = policies_response.json()
        counted = _odata_count(payload)
        policy_n = counted if counted is not None else Decimal(len(_odata_rows(payload)))
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="nfip_policies_in_force",
            period_start=today,
            period_end=today,
            value=policy_n,
            vintage="openfema",
            retrieval_url=policies_url,
        )
        if policy_n > 0:
            per_100 = (Decimal(count) / policy_n) * Decimal("100")
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code="nfip_claims_per_100_policies",
                period_start=today,
                period_end=today,
                value=per_100.quantize(Decimal("0.01")),
                vintage="openfema",
                retrieval_url=policies_url,
            )


def _state_abbr(geo: GeoKeySet) -> str:
    from deal_engine.constants import STATE_FIPS_TO_STUSAB

    return STATE_FIPS_TO_STUSAB.get(geo.state, "la").upper()


def _odata_rows(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise UnexpectedPayloadError("OpenFEMA payload was not an object")
    rows = payload.get("FimaNfipClaims") or payload.get("FimaNfipPolicies") or payload.get("items")
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise UnexpectedPayloadError("OpenFEMA items were not a list")
    return [row for row in rows if isinstance(row, dict)]


def _odata_count(payload: object) -> Decimal | None:
    if not isinstance(payload, dict):
        return None
    meta = payload.get("metadata")
    if isinstance(meta, dict) and meta.get("count") not in (None, ""):
        try:
            return Decimal(str(meta["count"]))
        except (InvalidOperation, ValueError):
            return None
    raw = payload.get("count") or payload.get("@odata.count")
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None


def _paid(row: dict[str, Any]) -> Decimal | None:
    total = Decimal("0")
    found = False
    for key in ("amountPaidOnBuildingClaim", "amountPaidOnContentsClaim"):
        raw = row.get(key)
        if raw in (None, ""):
            continue
        try:
            total += Decimal(str(raw))
            found = True
        except (InvalidOperation, ValueError):
            continue
    return total if found else None
