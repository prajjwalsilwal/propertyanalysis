"""Completeness is a first-class output: populated fraction by layer, never a footnote."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from deal_engine.adapters.registry import AdapterRegistry
from deal_engine.constants import CHECK_LIVE_MIN_COMPLETENESS, RING_MILES
from deal_engine.db.tables import adapter_run, metric, observation
from deal_engine.features.definitions import (
    DERIVED_METRICS,
    DERIVED_POSITIVE_DIFF,
    DERIVED_POSITIVE_INPUTS,
    DERIVED_REQUIRES_ANYWHERE,
    DERIVED_SAME_GEO_INPUTS,
)

LAYERS: dict[str, tuple[str, ...]] = {
    "geo": ("census_geocoder",),
    "census": ("census_acs", "census_pep", "census_bps"),
    "labor": ("bls_qcew", "bls_laus", "bea_regional"),
    "hud": ("hud_fmr", "hud_il", "hud_usps_vacancy", "hud_lihtc", "hud_picture_subsidized"),
    "risk": ("fema_nfhl", "fema_nri", "epa_echo", "usgs_elevation"),
    "flows": ("lehd_lodes", "irs_migration"),
    "satellite": ("planetary_computer",),
    "derived": ("derived",),
}


async def completeness(
    conn: AsyncConnection,
    registry: AdapterRegistry,
    *,
    market_id: str | None = None,
) -> dict[str, Any]:
    declared_by_adapter: dict[str, list[str]] = {
        adapter.code: [m.code for m in adapter.metrics] for adapter in registry.all()
    }
    declared_by_adapter["derived"] = [m.code for m in DERIVED_METRICS]

    populated_result = await conn.execute(
        select(metric.c.code, func.count(observation.c.obs_id))
        .select_from(observation.join(metric, observation.c.metric_id == metric.c.metric_id))
        .group_by(metric.c.code)
    )
    populated_counts = {row[0]: int(row[1]) for row in populated_result.all()}

    run_result = await conn.execute(select(adapter_run.c.adapter, adapter_run.c.status, adapter_run.c.rows_written))
    latest_status: dict[str, str] = {}
    for adapter, status, _rows in run_result.all():
        latest_status[str(adapter)] = str(status)

    layers_out: dict[str, Any] = {}
    total_declared = 0
    total_populated = 0
    for layer, adapter_codes in LAYERS.items():
        codes: list[str] = []
        for code in adapter_codes:
            declared_metrics = declared_by_adapter.get(code)
            if declared_metrics is None:
                codes.append(f"__missing_adapter__{code}")
            else:
                codes.extend(declared_metrics)
        unique_codes = list(dict.fromkeys(codes))
        have = [c for c in unique_codes if populated_counts.get(c, 0) > 0]
        declared_n = len(unique_codes)
        have_n = len(have)
        total_declared += declared_n
        total_populated += have_n
        layers_out[layer] = {
            "declared_metrics": declared_n,
            "populated_metrics": have_n,
            "fraction": (have_n / declared_n) if declared_n else None,
            "adapters": {
                code: {
                    "status": latest_status.get(code, "NOT_RUN"),
                    "declared": declared_by_adapter.get(code, []),
                    "populated": [m for m in declared_by_adapter.get(code, []) if populated_counts.get(m, 0) > 0],
                }
                for code in adapter_codes
            },
        }

    overall = (total_populated / total_declared) if total_declared else 0.0
    return {
        "market_id": market_id,
        "overall_fraction": overall,
        "declared_metrics": total_declared,
        "populated_metrics": total_populated,
        "layers": layers_out,
        "populated_counts": populated_counts,
    }


def live_gate_failures(
    completeness_report: dict[str, Any],
    runs: list[dict[str, Any]],
    observations: list[dict[str, Any]] | None = None,
    *,
    subject_address: str | None = None,
) -> list[str]:
    """Return human-readable failures for check-live. Empty list means the live bar is met."""
    failures: list[str] = []
    overall = float(completeness_report["overall_fraction"])
    if overall < CHECK_LIVE_MIN_COMPLETENESS:
        failures.append(
            f"overall completeness {overall:.4f} is below {CHECK_LIVE_MIN_COMPLETENESS:.2f}"
        )
    layers = completeness_report["layers"]
    for layer, data in layers.items():
        if layer == "satellite":
            continue
        fraction = data.get("fraction")
        if fraction is None or float(fraction) == 0.0:
            failures.append(f"layer {layer} completeness is {fraction}")
    for run in runs:
        status = str(run["status"])
        rows = int(run["rows_written"])
        adapter = str(run["adapter"])
        if adapter == "credentials":
            continue
        if status == "SUCCESS" and rows == 0:
            failures.append(f"{adapter} reported SUCCESS with zero rows")
        if status == "UNFINISHED":
            failures.append(f"{adapter} is UNFINISHED (not a valid stopping state)")
    if observations is not None:
        failures.extend(acs_county_only_failures(observations, subject_address=subject_address))
        failures.extend(derived_geo_coverage_failures(observations))
        if subject_address:
            failures.extend(subject_ring_failures(observations, subject_address))
    return failures


def acs_county_only_failures(
    observations: list[dict[str, Any]],
    *,
    subject_address: str | None = None,
) -> list[str]:
    """FAIL when any ACS metric exists only at county level (no tract or ring rows)."""
    from deal_engine.geo.address import normalize_address

    required_rings = {f"{miles}mi" for miles in RING_MILES}
    by_metric: dict[str, set[str]] = defaultdict(set)
    rings_by_metric: dict[str, set[str]] = defaultdict(set)
    wanted = normalize_address(subject_address) if subject_address else None
    for obs in observations:
        code = str(obs.get("metric_code", ""))
        if not code.startswith("acs_"):
            continue
        geo_type = str(obs.get("geo_type", ""))
        if geo_type == "ring":
            tagged = obs.get("subject_address")
            if wanted and (not tagged or normalize_address(str(tagged)) != wanted):
                continue
        by_metric[code].add(geo_type)
        if geo_type == "ring":
            rings_by_metric[code].add(str(obs.get("geo_code", "")))
    failures: list[str] = []
    for code, geos in sorted(by_metric.items()):
        if "tract" not in geos:
            failures.append(
                f"{code} exists only at {sorted(geos)} — tract-level ACS is required"
            )
        if "ring" not in geos:
            failures.append(
                f"{code} omits ring-level rows — ring-level ACS is required"
            )
        else:
            missing = sorted(required_rings - rings_by_metric[code])
            if missing:
                failures.append(f"{code} missing ring(s) {missing} — ring-level ACS is required")
    return failures


def _obs_number(obs: dict[str, Any]) -> Decimal | None:
    raw = obs.get("value")
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except InvalidOperation:
        return None


def _derived_computable(
    derived: str,
    geo: tuple[str, str],
    values: dict[str, dict[tuple[str, str], Decimal]],
) -> bool:
    for code in DERIVED_POSITIVE_INPUTS.get(derived, ()):
        amount = values.get(code, {}).get(geo)
        if amount is None or amount <= 0:
            return False
    for left, right in DERIVED_POSITIVE_DIFF.get(derived, ()):
        minuend = values.get(left, {}).get(geo)
        subtrahend = values.get(right, {}).get(geo)
        if minuend is None or subtrahend is None or (minuend - subtrahend) <= 0:
            return False
    return True


def derived_geo_coverage_failures(observations: list[dict[str, Any]]) -> list[str]:
    """FAIL when a derived metric is missing at a geo where all its inputs exist."""
    present: dict[str, set[tuple[str, str]]] = defaultdict(set)
    values: dict[str, dict[tuple[str, str], Decimal]] = defaultdict(dict)
    for obs in observations:
        if obs.get("value") is None and obs.get("value_text") is None:
            continue
        geo = (str(obs.get("geo_type", "")), str(obs.get("geo_code", "")))
        code = str(obs.get("metric_code", ""))
        present[code].add(geo)
        number = _obs_number(obs)
        if number is not None:
            values[code][geo] = number
    failures: list[str] = []
    for derived, inputs in DERIVED_SAME_GEO_INPUTS.items():
        extras = DERIVED_REQUIRES_ANYWHERE.get(derived, ())
        if any(not present.get(code) for code in extras):
            continue
        geos = [present.get(code, set()) for code in inputs]
        if not geos or any(len(g) == 0 for g in geos):
            continue
        required = {geo for geo in set.intersection(*geos) if _derived_computable(derived, geo, values)}
        have = present.get(derived, set())
        missing = sorted(required - have)
        for geo_type, geo_code in missing:
            failures.append(
                f"{derived} missing at {geo_type}:{geo_code} where inputs {list(inputs)} exist"
            )
    return failures


def subject_ring_failures(observations: list[dict[str, Any]], subject_address: str) -> list[str]:
    """FAIL when a deal/report has no 1/3/5-mile rings tagged with its own address."""
    from deal_engine.geo.address import normalize_address

    wanted = normalize_address(subject_address)
    required = {f"{miles}mi" for miles in RING_MILES}
    have: set[str] = set()
    for obs in observations:
        if str(obs.get("geo_type", "")) != "ring":
            continue
        tagged = obs.get("subject_address")
        if not tagged or normalize_address(str(tagged)) != wanted:
            continue
        have.add(str(obs.get("geo_code", "")))
    missing = sorted(required - have)
    if missing:
        return [
            f"no ring observations for subject_address {subject_address!r} "
            f"(missing {missing}); county/tract cannot substitute"
        ]
    return []


def layer_status_from_runs(runs: list[dict[str, Any]]) -> dict[str, list[str]]:
    by_layer: dict[str, list[str]] = defaultdict(list)
    adapter_to_layer = {code: layer for layer, codes in LAYERS.items() for code in codes}
    for run in runs:
        layer = adapter_to_layer.get(run["adapter"], "other")
        by_layer[layer].append(run["status"])
    return dict(by_layer)
