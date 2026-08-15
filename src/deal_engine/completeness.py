"""Completeness is a first-class output: populated fraction by layer, never a footnote."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from deal_engine.adapters.registry import AdapterRegistry
from deal_engine.db.tables import adapter_run, metric, observation
from deal_engine.features.definitions import DERIVED_METRICS

LAYERS: dict[str, tuple[str, ...]] = {
    "geo": ("census_geocoder",),
    "census": ("census_acs", "census_pep", "census_bps"),
    "labor": ("bls_qcew", "bls_laus", "bea_regional"),
    "hud": ("hud_fmr", "hud_il", "hud_usps_vacancy", "hud_lihtc"),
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


def layer_status_from_runs(runs: list[dict[str, Any]]) -> dict[str, list[str]]:
    by_layer: dict[str, list[str]] = defaultdict(list)
    adapter_to_layer = {code: layer for layer, codes in LAYERS.items() for code in codes}
    for run in runs:
        layer = adapter_to_layer.get(run["adapter"], "other")
        by_layer[layer].append(run["status"])
    return dict(by_layer)
