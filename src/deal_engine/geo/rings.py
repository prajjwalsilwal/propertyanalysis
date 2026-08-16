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


def area_weighted_mean_with_moe(
    triples: list[tuple[Decimal, Decimal | None, Decimal]],
) -> tuple[Decimal | None, Decimal | None]:
    """Area-weighted mean and approximate MOE (RSS of area-weighted component MOEs)."""
    pairs = [(value, area) for value, _moe, area in triples if area > 0]
    mean = area_weighted_mean(pairs)
    if mean is None:
        return None, None
    denom = sum((area for _v, _m, area in triples if area > 0), Decimal("0"))
    if denom <= 0:
        return mean, None
    if any(moe is None for _v, moe, area in triples if area > 0):
        return mean, None
    # Var(sum w_i X_i) ≈ sum w_i^2 Var(X_i); SE_i = moe_i/1.645.
    from deal_engine.readout.stats import ACS_Z_90

    var = Decimal("0")
    for _value, moe, area in triples:
        if area <= 0 or moe is None:
            continue
        weight = area / denom
        se = moe / ACS_Z_90
        var += (weight * se) ** 2
    moe_out = (var.sqrt() * ACS_Z_90) if var > 0 else Decimal("0")
    return mean, moe_out


def sum_values(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None
    return sum(values, Decimal("0"))


def sum_with_moe(
    pairs: list[tuple[Decimal, Decimal | None]],
) -> tuple[Decimal | None, Decimal | None]:
    if not pairs:
        return None, None
    total = sum((v for v, _m in pairs), Decimal("0"))
    if any(m is None for _v, m in pairs):
        return total, None
    from deal_engine.readout.stats import moe_of_sum

    return total, moe_of_sum([m for _v, m in pairs])
