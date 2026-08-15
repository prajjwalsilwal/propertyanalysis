"""2020 Census gazetteer (www2 zip). Place and tract land area / internal point."""

from __future__ import annotations

import csv
import io
import zipfile
from decimal import Decimal, InvalidOperation

from deal_engine.errors import UnexpectedPayloadError


def unzip_first_text(blob: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            names = archive.namelist()
            if not names:
                raise UnexpectedPayloadError("gazetteer zip was empty")
            return archive.read(names[0]).decode("latin-1")
    except zipfile.BadZipFile as exc:
        raise UnexpectedPayloadError("gazetteer payload was not a zip") from exc


def _records(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    if reader.fieldnames is None:
        raise UnexpectedPayloadError("gazetteer missing header")
    reader.fieldnames = [name.strip() for name in reader.fieldnames]
    out: list[dict[str, str]] = []
    for raw in reader:
        out.append({key.strip(): (value or "").strip() for key, value in raw.items() if key})
    return out


def place_record(text: str, geoid: str) -> dict[str, str] | None:
    for row in _records(text):
        if row.get("GEOID") == geoid:
            return row
    return None


def tract_records_for_county(text: str, county_fips: str) -> list[dict[str, str]]:
    return [row for row in _records(text) if row.get("GEOID", "").startswith(county_fips)]


def land_area_sqmi(record: dict[str, str]) -> Decimal:
    raw = record.get("ALAND_SQMI", "")
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise UnexpectedPayloadError(f"gazetteer ALAND_SQMI was non-numeric: {raw!r}") from exc


def internal_point(record: dict[str, str]) -> tuple[float, float]:
    try:
        lat = float(record["INTPTLAT"])
        lon = float(record["INTPTLONG"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UnexpectedPayloadError(f"gazetteer internal point missing: {record!r}") from exc
    return lat, lon
