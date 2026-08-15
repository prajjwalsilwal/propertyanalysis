"""Planetary Computer STAC — VIIRS nighttime lights only. Anonymous."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef

STAC_COLLECTIONS = "https://planetarycomputer.microsoft.com/api/stac/v1/collections"
VIIRS_NEEDLES: tuple[str, ...] = ("viirs", "nighttime", "night-time", "black-marble", "blackmarble", "dnb")


class _Collection(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str


class _Catalog(BaseModel):
    model_config = ConfigDict(extra="ignore")
    collections: list[_Collection]


class PlanetaryComputerAdapter:
    code = "planetary_computer"
    tier: Literal["A", "B", "C", "D"] = "C"
    supported_geo_types = frozenset({"place"})
    source = SourceDef(
        code="planetary_computer",
        name="Microsoft Planetary Computer STAC",
        tier="C",
        base_url="https://planetarycomputer.microsoft.com",
        cadence="monthly",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="viirs_ntl_monthly_mean",
            name="VIIRS nighttime lights monthly mean",
            unit="nW/cm2/sr",
            description="Monthly mean VIIRS DNB radiance over the place polygon, 2015 to present.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def _catalog(self) -> tuple[_Catalog, str, int]:
        response = await request_with_retry(self._client, "GET", STAC_COLLECTIONS)
        return _Catalog.model_validate(response.json()), STAC_COLLECTIONS, response.status_code

    def _viirs_ids(self, catalog: _Catalog) -> list[str]:
        found: list[str] = []
        for col in catalog.collections:
            lowered = col.id.lower()
            if any(needle in lowered for needle in VIIRS_NEEDLES):
                found.append(col.id)
        return found

    async def smoke_test(self) -> SmokeResult:
        try:
            catalog, url, status = await self._catalog()
        except (httpx.HTTPError, ValidationError) as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if status != 200:
            return SmokeResult(ok=False, status="BLOCKED_EXTERNAL", detail=f"HTTP {status} {url}", http_status=status)
        if not self._viirs_ids(catalog):
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail="No VIIRS/nighttime-lights collection in Planetary Computer STAC catalog (confirmed 2026-08-15)",
                http_status=status,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="VIIRS collection present", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = geo
        _ = since
        try:
            catalog, url, status = await self._catalog()
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        if status != 200:
            raise AdapterBlockedError(self.code, f"HTTP {status} {url}")
        ids = self._viirs_ids(catalog)
        if not ids:
            raise AdapterBlockedError(
                self.code,
                "No VIIRS/nighttime-lights collection in STAC catalog; not substituting another dataset",
            )
        # Collection exists — v0 still needs a raster mean over the place polygon.
        # Do not invent a radiance number. Block until the stats path is wired.
        raise AdapterBlockedError(
            self.code,
            f"VIIRS collection(s) {ids} present but raster mean path is not implemented",
        )
        yield  # pragma: no cover
