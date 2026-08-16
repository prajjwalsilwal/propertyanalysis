"""Adapter provides contract: which (metric_code, geo_type) pairs an adapter claims."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

# Prefer finer subject-level geos when an adapter supports several.
_GEO_PREFERENCE: tuple[str, ...] = (
    "block",
    "tract",
    "county",
    "zcta",
    "ring",
    "cbsa",
    "place",
)


def _primary_geo(supported: frozenset[str]) -> str:
    for geo in _GEO_PREFERENCE:
        if geo in supported:
            return geo
    if not supported:
        msg = "adapter has empty supported_geo_types"
        raise ValueError(msg)
    return sorted(supported)[0]


def adapter_provides(adapter: Any) -> Sequence[tuple[str, str]]:
    """Return (metric_code, geo_type) pairs this adapter claims to write."""
    override = getattr(adapter, "provides", None)
    if override is not None:
        return tuple(override)
    primary = _primary_geo(frozenset(adapter.supported_geo_types))
    return tuple((m.code, primary) for m in adapter.metrics)


def missing_provides(
    provides: Sequence[tuple[str, str]],
    written: set[str],
) -> list[str]:
    """Metric codes claimed in provides but absent from the written set."""
    return sorted({code for code, _geo in provides if code not in written})
