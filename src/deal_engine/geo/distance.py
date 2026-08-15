"""Haversine distance for ring joins. Radius constants live in deal_engine.constants."""

from __future__ import annotations

from math import atan2, cos, radians, sin, sqrt

from deal_engine.constants import EARTH_RADIUS_METERS


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1 = radians(lat1)
    rlon1 = radians(lon1)
    rlat2 = radians(lat2)
    rlon2 = radians(lon2)
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    half_chord = sin(dlat / 2) ** 2 + cos(rlat1) * cos(rlat2) * sin(dlon / 2) ** 2
    return EARTH_RADIUS_METERS * 2 * atan2(sqrt(half_chord), sqrt(1 - half_chord))
