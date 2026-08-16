"""HUD Multifamily / Section 8 contracts from the monthly preservation Excel extracts."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urljoin

import httpx

from deal_engine.constants import (
    EXCEL_EPOCH_YEAR,
    EXCEL_SERIAL_MAX,
    EXCEL_SERIAL_MIN,
    HUD_MF_CONTRACT_XLS_URL,
    HUD_MF_MAX_GEOCODES,
    HUD_MF_PRESERVATION_INDEX_URL,
    HUD_MF_PROPERTY_XLSX_URL,
    METERS_PER_MILE,
    RING_RADIUS_MILES,
)
from deal_engine.errors import AdapterBlockedError, GeoResolutionError, UnexpectedPayloadError
from deal_engine.geo.distance import haversine_meters
from deal_engine.geo.resolver import _fetch_match
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef
from deal_engine.xlsx import KeepRow, parse_spreadsheet_table

_EXPIRING_WINDOW_DAYS = 365 * 5


class HudMfSection8Adapter:
    code = "hud_mf_section8"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"ring", "tract"})
    source = SourceDef(
        code="hud_mf_section8",
        name="HUD Multifamily Section 8 contracts",
        tier="B",
        base_url="https://www.hud.gov",
        cadence="monthly",
        typical_lag_days=45,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="subsidized_properties",
            name="HUD MF subsidized properties",
            unit="count",
            description="Active HUD multifamily properties in the geography.",
        ),
        MetricDef(
            code="subsidized_units_by_program",
            name="HUD MF subsidized units by program",
            unit="units",
            description="Assisted units; value_text is the program name.",
        ),
        MetricDef(
            code="units_expiring_within_5yr",
            name="HUD MF units expiring within 5 years",
            unit="units",
            description="Assisted units whose current contract expiration is within 5 years.",
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", HUD_MF_PRESERVATION_INDEX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return http_smoke(
                HUD_MF_PRESERVATION_INDEX_URL,
                response.status_code,
                ok_detail="HUD MF preservation index reachable",
            )
        return SmokeResult(
            ok=True,
            status="SUCCESS",
            detail="HUD MF preservation index reachable",
            http_status=200,
        )

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        property_url, contract_url = await self._resolve_file_urls()
        properties = await self._load_table(property_url, keep=_keep_subject_county(geo))
        property_ids = {(row.get("property_id") or "").strip() for row in properties}
        property_ids.discard("")
        contracts = await self._load_table(contract_url, keep=_keep_property_ids(property_ids))
        contracts_by_pid = _index_contracts(contracts)
        candidates: list[dict[str, Any]] = []
        for raw in properties:
            normalized = _normalize_property(raw)
            if normalized is not None:
                candidates.append(normalized)
        local = [row for row in candidates if _in_subject_county(row, geo)]
        local.sort(key=lambda row: _geocode_priority(row, geo))
        located: list[dict[str, Any]] = []
        skipped_missing_coords = 0
        geocodes = 0
        for row in local:
            lat = _float(row.get("latitude") or row.get("lat"))
            lon = _float(row.get("longitude") or row.get("lon"))
            if lat is not None and lon is not None:
                row["lat"], row["lon"] = lat, lon
                located.append(row)
                continue
            if geocodes >= HUD_MF_MAX_GEOCODES:
                skipped_missing_coords += 1
                continue
            geocodes += 1
            coords = await self._coords_for(row)
            if coords is None:
                skipped_missing_coords += 1
                continue
            row["lat"], row["lon"] = coords
            located.append(row)
        if local and not located:
            raise AdapterBlockedError(
                self.code,
                "HUD MF property rows for this county had no lat/lon and could not be geocoded; not written as zero",
            )
        in_ring = [
            row
            for row in located
            if haversine_meters(geo.lat, geo.lon, float(row["lat"]), float(row["lon"]))
            <= RING_RADIUS_MILES * METERS_PER_MILE
        ]
        today = date.today()
        horizon = today + timedelta(days=_EXPIRING_WINDOW_DAYS)
        in_tract = [row for row in located if _in_subject_tract(row, geo)]
        if any(str(row.get("tract") or "").strip() for row in located) and geo.tract:
            for obs in _geo_observations(
                in_tract,
                contracts_by_pid,
                horizon,
                geo_type="tract",
                geo_code=geo.tract,
                geo_name=geo.names.get("tract") or geo.tract,
                today=today,
                property_url=property_url,
                contract_url=contract_url,
                subject_address=geo.address,
                emit_expiring=True,
            ):
                yield obs
        for obs in _geo_observations(
            in_ring,
            contracts_by_pid,
            horizon,
            geo_type="ring",
            geo_code="3mi",
            geo_name="3-mile ring",
            today=today,
            property_url=property_url,
            contract_url=contract_url,
            subject_address=geo.address,
            emit_expiring=not (skipped_missing_coords and not in_ring and not located),
        ):
            yield obs

    async def _resolve_file_urls(self) -> tuple[str, str]:
        try:
            response = await request_with_retry(self._client, "GET", HUD_MF_PRESERVATION_INDEX_URL)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200:
            raise AdapterBlockedError(
                self.code,
                f"HTTP {response.status_code} {HUD_MF_PRESERVATION_INDEX_URL}",
            )
        hrefs = re.findall(r'href=["\']([^"\']+)["\']', response.text, flags=re.I)
        property_url = _first_href(hrefs, "activeportfolioprop") or HUD_MF_PROPERTY_XLSX_URL
        contract_url = _first_href(hrefs, "contractrenewa") or HUD_MF_CONTRACT_XLS_URL
        return (
            urljoin(HUD_MF_PRESERVATION_INDEX_URL, property_url),
            urljoin(HUD_MF_PRESERVATION_INDEX_URL, contract_url),
        )

    async def _load_table(self, url: str, keep: KeepRow | None = None) -> list[dict[str, str]]:
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            raise AdapterBlockedError(self.code, str(exc)) from exc
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(
                self.code,
                f"HTTP {response.status_code} {url} (index {HUD_MF_PRESERVATION_INDEX_URL})",
            )
        try:
            rows = parse_spreadsheet_table(response.content, keep=keep)
        except UnexpectedPayloadError as exc:
            raise AdapterBlockedError(self.code, f"{url}: {exc}") from exc
        return [{str(k).strip().lower(): (v or "").strip() for k, v in row.items()} for row in rows]

    async def _coords_for(self, row: dict[str, Any]) -> tuple[float, float] | None:
        lat = _float(row.get("latitude") or row.get("lat"))
        lon = _float(row.get("longitude") or row.get("lon"))
        if lat is not None and lon is not None:
            return lat, lon
        address = str(row.get("address") or "").strip()
        if not address:
            return None
        try:
            match, _url = await _fetch_match(self._client, address, extra_layers=False)
        except (GeoResolutionError, UnexpectedPayloadError, httpx.HTTPError):
            return None
        return match.coordinates.y, match.coordinates.x


def _first_href(hrefs: list[str], needle: str) -> str | None:
    for href in hrefs:
        if needle in href.lower():
            return href
    return None


def _geo_observations(
    properties: list[dict[str, Any]],
    contracts_by_pid: dict[str, list[dict[str, Any]]],
    horizon: date,
    *,
    geo_type: str,
    geo_code: str,
    geo_name: str,
    today: date,
    property_url: str,
    contract_url: str,
    subject_address: str,
    emit_expiring: bool,
) -> list[Observation]:
    property_ids = {str(row["property_id"]) for row in properties}
    units_by_program: dict[str, int] = {}
    expiring_units = 0
    earliest: date | None = None
    for row in properties:
        pid = str(row["property_id"])
        linked = contracts_by_pid.get(pid, [])
        if linked:
            for contract in linked:
                program = contract["program"]
                units = contract["units"]
                units_by_program[program] = units_by_program.get(program, 0) + units
                exp = contract["expiration"]
                if exp is not None and exp <= horizon:
                    expiring_units += units
                    if earliest is None or exp < earliest:
                        earliest = exp
        else:
            program = str(row.get("program") or "HUD MF")
            units = int(row.get("units") or 0)
            units_by_program[program] = units_by_program.get(program, 0) + units
    out = [
        Observation(
            geo_type=geo_type,
            geo_code=geo_code,
            geo_name=geo_name,
            metric_code="subsidized_properties",
            period_start=today,
            period_end=today,
            value=Decimal(len(property_ids)),
            vintage="hud_mf",
            retrieval_url=property_url,
            subject_address=subject_address,
        )
    ]
    for program, units in sorted(units_by_program.items()):
        out.append(
            Observation(
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
                metric_code="subsidized_units_by_program",
                period_start=today,
                period_end=today,
                value=Decimal(units),
                value_text=program,
                vintage="hud_mf",
                retrieval_url=contract_url,
                subject_address=subject_address,
            )
        )
    if emit_expiring:
        out.append(
            Observation(
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
                metric_code="units_expiring_within_5yr",
                period_start=today,
                period_end=today,
                value=Decimal(expiring_units),
                value_text=json.dumps(
                    {"earliest_expiration": None if earliest is None else earliest.isoformat()}
                ),
                vintage="hud_mf",
                retrieval_url=contract_url,
                subject_address=subject_address,
            )
        )
    return out


def _geocode_priority(row: dict[str, Any], geo: GeoKeySet) -> tuple[int, str]:
    address = str(row.get("address") or "").lower()
    zcta = (geo.zcta or "").strip()
    if zcta and zcta in address:
        return (0, str(row.get("property_id") or ""))
    if "sulphur" in address or "carlyss" in address:
        return (1, str(row.get("property_id") or ""))
    return (2, str(row.get("property_id") or ""))


def _in_subject_tract(row: dict[str, Any], geo: GeoKeySet) -> bool:
    if not geo.tract:
        return False
    digits = "".join(ch for ch in str(row.get("tract") or "") if ch.isdigit())
    if len(digits) >= 11:
        digits = digits[-11:]
    return digits == geo.tract


def _keep_subject_county(geo: GeoKeySet) -> KeepRow:
    county3 = geo.county[-3:]
    allowed_state = {geo.state, geo.state.lstrip("0"), "LA", "LOUISIANA"}

    def keep(row: dict[str, str]) -> bool:
        keys = {str(k).strip().lower(): (v or "").strip() for k, v in row.items()}
        state = (keys.get("state_code") or keys.get("state") or "").upper()
        if state not in allowed_state:
            return False
        digits = "".join(ch for ch in (keys.get("county_code") or keys.get("county") or "") if ch.isdigit())
        return bool(digits) and digits[-3:].zfill(3) == county3

    return keep


def _keep_property_ids(property_ids: set[str]) -> KeepRow:
    def keep(row: dict[str, str]) -> bool:
        keys = {str(k).strip().lower(): (v or "").strip() for k, v in row.items()}
        return (keys.get("property_id") or "") in property_ids

    return keep


def _in_subject_county(row: dict[str, Any], geo: GeoKeySet) -> bool:
    state = str(row.get("state") or "").strip().upper()
    if state not in {geo.state, geo.state.lstrip("0"), "LA", "LOUISIANA"}:
        return False
    digits = "".join(ch for ch in str(row.get("county") or "") if ch.isdigit())
    return bool(digits) and digits[-3:].zfill(3) == geo.county[-3:]


def _normalize_property(row: dict[str, str]) -> dict[str, Any] | None:
    pid = (row.get("property_id") or "").strip()
    if not pid:
        return None
    city = (row.get("city_name_text") or row.get("city") or "").strip()
    street = (row.get("address_line1_text") or row.get("address") or "").strip()
    state = (row.get("state_code") or row.get("state") or "").strip()
    zip_code = (row.get("zip_code") or "").strip()
    address = ", ".join(part for part in (street, city, state, zip_code) if part)
    units_raw = row.get("total_assisted_unit_count") or row.get("total_unit_count") or "0"
    program = "Section 8" if (row.get("is_sec8_ind") or "").upper() in {"Y", "1", "TRUE"} else "HUD MF"
    return {
        "property_id": pid,
        "state": state,
        "county": row.get("county_code") or row.get("county") or "",
        "address": address,
        "latitude": row.get("latitude") or row.get("lat") or "",
        "longitude": row.get("longitude") or row.get("lon") or "",
        "units": _int(units_raw),
        "program": program,
        "tract": row.get("census_tract") or row.get("tract") or "",
    }


def _index_contracts(rows: list[dict[str, str]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        pid = (row.get("property_id") or "").strip()
        if not pid:
            continue
        exp = _parse_date(
            row.get("tracs_current_expiration_date") or row.get("tracs_overall_expiration_date") or ""
        )
        program = (
            (row.get("program_type_name") or row.get("program_category") or row.get("program_type_group_name") or "HAP")
            .strip()
            or "HAP"
        )
        units = _int(row.get("assisted_units_count") or row.get("maximum_contract_unit_count") or "0")
        out.setdefault(pid, []).append({"program": program, "units": units, "expiration": exp})
    return out


def _parse_date(raw: str) -> date | None:
    text = raw.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text)
    try:
        serial = float(text)
    except ValueError:
        return None
    if EXCEL_SERIAL_MIN < serial < EXCEL_SERIAL_MAX:
        from datetime import datetime as dt

        return (dt(EXCEL_EPOCH_YEAR, 12, 30) + timedelta(days=serial)).date()
    return None


def _float(raw: object) -> float | None:
    if raw in (None, ""):
        return None
    try:
        return float(str(raw))
    except ValueError:
        return None


def _int(raw: str) -> int:
    try:
        return int(Decimal(raw.replace(",", "")))
    except (InvalidOperation, ValueError):
        return 0
