"""HUD LIHTC public microdata zip. No token. 3-mile ring around the subject."""

from __future__ import annotations

import csv
import io
import json
import struct
import zipfile
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

import httpx

from deal_engine.constants import LIHTC_ZIP_URL, METERS_PER_MILE, RING_MILES, RING_RADIUS_MILES
from deal_engine.errors import AdapterBlockedError, UnexpectedPayloadError
from deal_engine.geo.distance import haversine_meters
from deal_engine.http_client import http_smoke, request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


class HudLihtcAdapter:
    code = "hud_lihtc"
    tier: Literal["A", "B", "C", "D"] = "B"
    supported_geo_types = frozenset({"block", "ring"})
    source = SourceDef(
        code="hud_lihtc",
        name="HUD LIHTC Database",
        tier="B",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=365,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(
            code="lihtc_property_count_3mi",
            name="LIHTC properties within 3 miles",
            unit="count",
            description="LIHTC properties whose point is within 3 miles of the subject.",
        ),
        MetricDef(
            code="lihtc_units_3mi",
            name="LIHTC units within 3 miles (source)",
            unit="units",
            description="LIHTC units in properties whose point is within 3 miles of the subject.",
        ),
        MetricDef(
            code="lihtc_units",
            name="LIHTC units within ring",
            unit="units",
            description=(
                "LIHTC units in properties whose point is within the named ring "
                "(geo_code 1mi/3mi/5mi). Same-ring denominator required for concentration."
            ),
        ),
    )

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def smoke_test(self) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", LIHTC_ZIP_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return http_smoke(LIHTC_ZIP_URL, response.status_code, ok_detail="LIHTC zip reachable")
        if not response.content:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"LIHTC zip was empty (status {response.status_code}); CDN may be rejecting the User-Agent",
                http_status=response.status_code,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="LIHTC zip reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        response = await request_with_retry(self._client, "GET", LIHTC_ZIP_URL)
        if response.status_code != 200 or not response.content:
            raise AdapterBlockedError(
                self.code,
                f"HTTP {response.status_code} empty={not response.content} {LIHTC_ZIP_URL}",
            )
        points = _load_lihtc_points(response.content)
        today = date.today()
        count, units, year_counts = _sum_within(points, geo.lat, geo.lon, RING_RADIUS_MILES * METERS_PER_MILE)
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="lihtc_property_count_3mi",
            period_start=today,
            period_end=today,
            value=Decimal(count),
            vintage="lihtcpub",
            retrieval_url=LIHTC_ZIP_URL,
        )
        yield Observation(
            geo_type="block",
            geo_code=geo.block or geo.county,
            metric_code="lihtc_units_3mi",
            period_start=today,
            period_end=today,
            value=Decimal(units),
            value_text=json.dumps({"yr_pis": year_counts}, sort_keys=True),
            vintage="lihtcpub",
            retrieval_url=LIHTC_ZIP_URL,
        )
        for miles in RING_MILES:
            _count, ring_units, ring_years = _sum_within(
                points, geo.lat, geo.lon, miles * METERS_PER_MILE
            )
            yield Observation(
                geo_type="ring",
                geo_code=f"{miles}mi",
                geo_name=f"{miles}-mile ring",
                metric_code="lihtc_units",
                period_start=today,
                period_end=today,
                value=Decimal(ring_units),
                value_text=json.dumps({"yr_pis": ring_years}, sort_keys=True),
                vintage="lihtcpub",
                retrieval_url=LIHTC_ZIP_URL,
                subject_address=geo.address,
            )


def _load_lihtc_points(blob: bytes) -> list[tuple[float, float, int | None, str]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise UnexpectedPayloadError(f"LIHTC payload is not a zip: {exc}") from exc
    csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    dbf_names = [name for name in archive.namelist() if name.lower().endswith(".dbf")]
    if csv_names:
        with archive.open(csv_names[0]) as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace")
            rows = list(csv.DictReader(text))
            fieldnames = list(rows[0].keys()) if rows else []
    elif dbf_names:
        with archive.open(dbf_names[0]) as handle:
            rows = _read_dbf_records(handle.read())
            fieldnames = list(rows[0].keys()) if rows else []
    else:
        raise UnexpectedPayloadError(f"LIHTC zip contained no CSV or DBF: {archive.namelist()}")
    if not rows:
        raise UnexpectedPayloadError("LIHTC table had zero property rows")
    fields = {name.lower(): name for name in fieldnames}
    lat_key = _first_field(fields, ("latitude", "lat"))
    lon_key = _first_field(fields, ("longitude", "lon", "long"))
    units_key = _first_field(fields, ("n_units", "nunits", "li_units", "liunits"))
    year_key = fields.get("yr_pis") or fields.get("year_pis")
    if lat_key is None or lon_key is None:
        raise UnexpectedPayloadError(f"LIHTC table missing lat/lon columns: {fieldnames}")
    points: list[tuple[float, float, int | None, str]] = []
    for raw in rows:
        point_lat = _parse_float(raw.get(lat_key, ""))
        point_lon = _parse_float(raw.get(lon_key, ""))
        if point_lat is None or point_lon is None:
            continue
        parsed_units = _parse_int(raw.get(units_key, "")) if units_key is not None else None
        year = raw.get(year_key, "").strip() if year_key is not None else ""
        points.append((point_lat, point_lon, parsed_units, year))
    return points


def _sum_within(
    points: list[tuple[float, float, int | None, str]],
    lat: float,
    lon: float,
    radius_meters: float,
) -> tuple[int, int, dict[str, int]]:
    count = 0
    units = 0
    years: Counter[str] = Counter()
    for point_lat, point_lon, parsed_units, year in points:
        if haversine_meters(lat, lon, point_lat, point_lon) > radius_meters:
            continue
        count += 1
        if parsed_units is not None:
            units += parsed_units
        if year:
            years[year] += 1
    return count, units, dict(years)


DBF_HEADER_BYTES = 32
DBF_FIELD_BYTES = 32
DBF_HEADER_TERMINATOR = 13
DBF_NAME_WIDTH = 11
DBF_LENGTH_OFFSET = 16


def _read_dbf_records(data: bytes) -> list[dict[str, str]]:
    """Minimal dBase III reader for HUD LIHTCPUB.DBF. No memo fields."""
    if len(data) < DBF_HEADER_BYTES:
        raise UnexpectedPayloadError("LIHTC DBF header too short")
    rec_count = struct.unpack_from("<I", data, 4)[0]
    header_len = struct.unpack_from("<H", data, 8)[0]
    rec_len = struct.unpack_from("<H", data, 10)[0]
    fields: list[tuple[str, int]] = []
    offset = DBF_HEADER_BYTES
    while offset < header_len and data[offset] != DBF_HEADER_TERMINATOR:
        name = data[offset : offset + DBF_NAME_WIDTH].split(b"\x00", 1)[0].decode("ascii", "replace")
        length = data[offset + DBF_LENGTH_OFFSET]
        fields.append((name, length))
        offset += DBF_FIELD_BYTES
    records: list[dict[str, str]] = []
    pos = header_len
    for _ in range(rec_count):
        if pos + rec_len > len(data):
            break
        chunk = data[pos : pos + rec_len]
        pos += rec_len
        if chunk[0:1] == b"*":
            continue
        cursor = 1
        row: dict[str, str] = {}
        for name, length in fields:
            raw = chunk[cursor : cursor + length].decode("latin-1", "replace").strip()
            cursor += length
            row[name] = raw
        records.append(row)
    return records


def _first_field(fields: dict[str, str], candidates: tuple[str, ...]) -> str | None:
    for candidate in candidates:
        if candidate in fields:
            return fields[candidate]
    return None


def _parse_float(raw: str) -> float | None:
    token = raw.strip()
    if token == "":
        return None
    try:
        return float(token)
    except ValueError:
        return None


def _parse_int(raw: str) -> int | None:
    token = raw.strip()
    if token == "":
        return None
    try:
        return int(Decimal(token))
    except (InvalidOperation, ValueError):
        return None
