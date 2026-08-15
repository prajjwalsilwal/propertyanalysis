"""Census Geocoder resolver. No API key. Two requests: default geographies + extra layers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import GEOCODER_EXTRA_LAYERS
from deal_engine.errors import GeoResolutionError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, SmokeResult

GEOCODER_BASE = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"

LAYER_TO_KEY: dict[str, str] = {
    "States": "state",
    "Counties": "county",
    "Incorporated Places": "place",
    "Census Tracts": "tract",
    "2020 Census Blocks": "block",
    "Metropolitan Statistical Areas": "cbsa",
    "2020 Census ZIP Code Tabulation Areas": "zcta",
    "Unified School Districts": "school_district",
}


class _Coordinates(BaseModel):
    model_config = ConfigDict(extra="ignore")
    x: float
    y: float


class _AddressMatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    coordinates: _Coordinates
    geographies: dict[str, list[dict[str, Any]]]
    matchedAddress: str | None = None


class _GeocoderResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    addressMatches: list[_AddressMatch]


class _GeocoderResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    result: _GeocoderResult


def _build_url(address: str, *, extra_layers: bool) -> str:
    params: dict[str, str] = {
        "address": address,
        "benchmark": "Public_AR_Current",
        "vintage": "Current_Current",
        "format": "json",
    }
    if extra_layers:
        params["layers"] = GEOCODER_EXTRA_LAYERS
    return f"{GEOCODER_BASE}?{urlencode(params)}"


def _first_geoid(geographies: dict[str, list[dict[str, Any]]], layer: str) -> tuple[str, str] | None:
    rows = geographies.get(layer) or []
    if not rows:
        return None
    geoid = rows[0].get("GEOID")
    if not isinstance(geoid, str) or not geoid:
        return None
    name = rows[0].get("NAME")
    name_str = name if isinstance(name, str) else None
    return geoid, name_str or geoid


async def _fetch_match(
    client: httpx.AsyncClient,
    address: str,
    *,
    extra_layers: bool,
) -> tuple[_AddressMatch, str]:
    url = _build_url(address, extra_layers=extra_layers)
    response = await request_with_retry(client, "GET", url)
    if response.status_code != 200:
        msg = f"Census Geocoder HTTP {response.status_code} for {url}"
        raise GeoResolutionError(msg)
    try:
        payload = _GeocoderResponse.model_validate(response.json())
    except ValidationError as exc:
        raise UnexpectedPayloadError(f"Census Geocoder shape mismatch: {exc}") from exc
    if not payload.result.addressMatches:
        msg = f"Census Geocoder returned no matches for {address!r}"
        raise GeoResolutionError(msg)
    return payload.result.addressMatches[0], url


async def resolve_address(client: httpx.AsyncClient, address: str) -> GeoKeySet:
    primary, primary_url = await _fetch_match(client, address, extra_layers=False)
    extra, _extra_url = await _fetch_match(client, address, extra_layers=True)
    merged: dict[str, list[dict[str, Any]]] = {}
    merged.update(primary.geographies)
    merged.update(extra.geographies)

    extracted: dict[str, str] = {}
    names: dict[str, str] = {}
    for layer, key in LAYER_TO_KEY.items():
        found = _first_geoid(merged, layer)
        if found is None:
            continue
        geoid, name = found
        extracted[key] = geoid
        names[key] = name
    if "place" not in extracted:
        cdp = _first_geoid(merged, "Census Designated Places")
        if cdp is not None:
            extracted["place"] = cdp[0]
            names["place"] = cdp[1]


    required = ("state", "county")
    missing = [k for k in required if k not in extracted]
    if missing:
        msg = f"Census Geocoder missing required geographies {missing} for {address!r}"
        raise GeoResolutionError(msg)

    now = datetime.now(UTC).isoformat()
    return GeoKeySet(
        address=address,
        matched_address=primary.matchedAddress or extra.matchedAddress or address,
        lat=primary.coordinates.y,
        lon=primary.coordinates.x,
        state=extracted["state"],
        county=extracted["county"],
        place=extracted.get("place"),
        tract=extracted.get("tract"),
        block=extracted.get("block"),
        cbsa=extracted.get("cbsa"),
        zcta=extracted.get("zcta"),
        school_district=extracted.get("school_district"),
        names=names,
        retrieval_url=primary_url,
        retrieved_at_iso=now,
    )


async def smoke_test(client: httpx.AsyncClient) -> SmokeResult:
    url = _build_url("4600 Silver Hill Rd, Washington, DC 20233", extra_layers=False)
    try:
        response = await request_with_retry(client, "GET", url)
    except httpx.HTTPError as exc:
        return SmokeResult(ok=False, status="FAILED", detail=str(exc))
    if response.status_code != 200:
        return SmokeResult(
            ok=False,
            status="BLOCKED_EXTERNAL",
            detail=f"HTTP {response.status_code} {url}",
            http_status=response.status_code,
        )
    try:
        payload = _GeocoderResponse.model_validate(response.json())
    except ValidationError as exc:
        return SmokeResult(ok=False, status="FAILED", detail=f"shape mismatch: {exc}")
    if not payload.result.addressMatches:
        return SmokeResult(ok=False, status="FAILED", detail="no matches on known Census HQ address")
    return SmokeResult(ok=True, status="SUCCESS", detail="geocoder reachable", http_status=200)
