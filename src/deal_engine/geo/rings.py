"""Ring membership and area-weighted aggregation over tract centroids."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.constants import METERS_PER_MILE
from deal_engine.geo.distance import haversine_meters


def tracts_in_ring(
    tracts: list[dict[str, float | Decimal | str]],
    *,
    subject_lat: float,
    subject_lon: float,
    radius_miles: int,
) -> list[dict[str, float | Decimal | str]]:
    """Return tracts whose gazetteer centroid falls within radius_miles of the subject."""
    limit_m = float(radius_miles) * METERS_PER_MILE
    out: list[dict[str, float | Decimal | str]] = []
    for tract in tracts:
        lat = float(tract["lat"])
        lon = float(tract["lon"])
        if haversine_meters(subject_lat, subject_lon, lat, lon) <= limit_m:
            out.append(tract)
    return out


def area_weighted_mean(
    pairs: list[tuple[Decimal, Decimal]],
) -> Decimal | None:
    """Weighted mean of values by land area. Empty or zero-area => None."""
    numer = Decimal("0")
    denom = Decimal("0")
    for value, area in pairs:
        if area <= 0:
            continue
        numer += value * area
        denom += area
    if denom <= 0:
        return None
    return numer / denom


def sum_values(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None
    return sum(values, Decimal("0"))
