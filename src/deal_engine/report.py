"""Market profile report: every number carries source URL and timestamp."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.adapters import create_registry
from deal_engine.completeness import completeness
from deal_engine.constants import (
    DISCREPANCIES_FILENAME,
    LODES_TOP_SECTORS,
    NAICS_SECTOR_LABELS,
    RING_MILES,
)
from deal_engine.db.engine import make_engine
from deal_engine.db.tables import adapter_run, geography, metric, observation, source
from deal_engine.db.writer import latest_snapshot_address
from deal_engine.errors import RingDataMissingError
from deal_engine.geo.address import normalize_address
from deal_engine.http_client import build_client
from deal_engine.ingest import overall_run_status
from deal_engine.settings import Settings, get_settings, missing_production_credentials


async def build_report(
    market_id: str,
    *,
    engine: AsyncEngine | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    db = engine or make_engine(settings=cfg)
    owns = engine is None
    http = build_client()
    try:
        registry = create_registry(http, settings=cfg)
        async with db.connect() as conn:
            stmt = (
                select(
                    geography.c.geo_type,
                    geography.c.geo_code,
                    geography.c.name,
                    metric.c.code.label("metric_code"),
                    metric.c.name.label("metric_name"),
                    metric.c.unit,
                    metric.c.is_derived,
                    source.c.code.label("source_code"),
                    source.c.base_url,
                    observation.c.period_start,
                    observation.c.period_end,
                    observation.c.value,
                    observation.c.value_text,
                    observation.c.vintage,
                    observation.c.retrieved_at,
                    observation.c.retrieval_url,
                    observation.c.quality_flag,
                    observation.c.moe,
                    observation.c.subject_address,
                )
                .select_from(
                    observation.join(geography, observation.c.geo_id == geography.c.geo_id)
                    .join(metric, observation.c.metric_id == metric.c.metric_id)
                    .join(source, observation.c.source_id == source.c.source_id)
                )
                .order_by(metric.c.code, geography.c.geo_type, observation.c.period_start)
            )
            result = await conn.execute(stmt)
            observations: list[dict[str, Any]] = []
            for rec in result.mappings().all():
                observations.append(
                    {
                        "geo_type": rec["geo_type"],
                        "geo_code": rec["geo_code"],
                        "geo_name": rec["name"],
                        "metric_code": rec["metric_code"],
                        "metric_name": rec["metric_name"],
                        "unit": rec["unit"],
                        "is_derived": rec["is_derived"],
                        "source_code": rec["source_code"],
                        "value": str(rec["value"]) if rec["value"] is not None else None,
                        "value_text": rec["value_text"],
                        "moe": str(rec["moe"]) if rec["moe"] is not None else None,
                        "period_start": rec["period_start"].isoformat(),
                        "period_end": rec["period_end"].isoformat(),
                        "vintage": rec["vintage"],
                        "retrieved_at": rec["retrieved_at"].isoformat(),
                        "retrieval_url": rec["retrieval_url"],
                        "quality_flag": rec["quality_flag"],
                        "subject_address": rec["subject_address"],
                    }
                )
            complete = await completeness(conn, registry, market_id=market_id)
            subject_address = await latest_snapshot_address(conn, market_id)
            run_rows = await conn.execute(
                select(
                    adapter_run.c.adapter,
                    adapter_run.c.status,
                    adapter_run.c.rows_written,
                    adapter_run.c.error,
                ).order_by(adapter_run.c.run_id)
            )
            adapter_runs: list[dict[str, Any]] = []
            latest: dict[str, dict[str, Any]] = {}
            for rec in run_rows.mappings().all():
                item = {
                    "adapter": rec["adapter"],
                    "status": rec["status"],
                    "rows_written": int(rec["rows_written"] or 0),
                    "error": rec["error"],
                }
                adapter_runs.append(item)
                latest[str(rec["adapter"])] = item
        missing = missing_production_credentials(cfg)
        statuses = [row["status"] for code, row in latest.items() if code != "credentials"]
        run_status = overall_run_status(missing_credentials=missing, adapter_statuses=statuses)
        if subject_address:
            require_subject_rings(observations, subject_address)
        return {
            "market_id": market_id,
            "subject_address": subject_address,
            "run_status": run_status,
            "missing_credentials": missing,
            "observation_count": len(observations),
            "observations": observations,
            "completeness": complete,
            "adapter_runs": adapter_runs,
        }
    finally:
        await http.aclose()
        if owns:
            await db.dispose()


def require_subject_rings(observations: list[dict[str, Any]], subject_address: str) -> None:
    """Refuse to render when this address has no 1/3/5-mile ring rows of its own."""
    required = {f"{miles}mi" for miles in RING_MILES}
    have: set[str] = set()
    wanted = normalize_address(subject_address)
    for obs in observations:
        if str(obs.get("geo_type", "")) != "ring":
            continue
        tagged = obs.get("subject_address")
        if not tagged or normalize_address(str(tagged)) != wanted:
            continue
        have.add(str(obs.get("geo_code", "")))
    if required - have:
        raise RingDataMissingError(subject_address)


def ring_value(
    observations: list[dict[str, Any]],
    metric_code: str,
    ring_code: str,
    subject_address: str,
) -> Decimal:
    """Resolve a ring cell only from observations tagged with this subject_address."""
    require_subject_rings(observations, subject_address)
    wanted = normalize_address(subject_address)
    for obs in observations:
        if str(obs.get("metric_code")) != metric_code:
            continue
        if str(obs.get("geo_type")) != "ring":
            continue
        if str(obs.get("geo_code")) != ring_code:
            continue
        tagged = obs.get("subject_address")
        if not tagged or normalize_address(str(tagged)) != wanted:
            continue
        if obs.get("value") is None:
            continue
        return Decimal(str(obs["value"]))
    raise RingDataMissingError(subject_address)


def write_report(report: dict[str, Any], path: Path) -> None:
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def render_report_text(report: dict[str, Any], *, discrepancies: str | None = None) -> str:
    lines: list[str] = []
    complete = report["completeness"]
    lines.append(f"market: {report['market_id']}")
    lines.append(f"subject_address: {report.get('subject_address') or '(missing)'}")
    lines.append(f"run_status: {report.get('run_status')}")
    missing = report.get("missing_credentials") or []
    lines.append(f"missing_credentials: {', '.join(missing) if missing else '(none)'}")
    lines.append(
        f"overall completeness: {complete['overall_fraction']:.4f} "
        f"({complete['populated_metrics']}/{complete['declared_metrics']})"
    )
    lines.append("")
    lines.append("per-layer completeness")
    lines.append(f"{'layer':<12} {'frac':>8} {'pop':>5} {'decl':>5}")
    for layer, data in complete["layers"].items():
        frac = data.get("fraction")
        frac_s = f"{float(frac):.4f}" if frac is not None else "n/a"
        lines.append(
            f"{layer:<12} {frac_s:>8} {data['populated_metrics']:>5} {data['declared_metrics']:>5}"
        )
    lines.append("")
    lodes_lines = _lodes_readout(report["observations"])
    if lodes_lines:
        lines.extend(lodes_lines)
        lines.append("")
    subject = str(report.get("subject_address") or "")
    if subject:
        require_subject_rings(report["observations"], subject)
    sections = _observation_sections(report["observations"], subject_address=subject or None)
    for title, rows in sections:
        lines.append(title)
        lines.append(f"{'metric':<36} {'geo':<22} {'value':<16} {'source':<18} retrieved_at")
        for obs in rows:
            geo = f"{obs['geo_type']}:{obs['geo_code']}"
            value = obs["value"] if obs["value"] is not None else obs.get("value_text") or ""
            lines.append(
                f"{obs['metric_code']:<36} {geo:<22} {value!s:<16} "
                f"{obs['source_code']:<18} {obs['retrieved_at']}"
            )
            lines.append(f"  {obs['retrieval_url']}")
        lines.append("")
    lines.append("adapter status")
    lines.append(f"{'adapter':<24} {'status':<18} {'rows':>6} error")
    seen: set[str] = set()
    ordered: list[dict[str, Any]] = []
    for row in reversed(report.get("adapter_runs") or []):
        code = str(row["adapter"])
        if code in seen or code == "credentials":
            continue
        seen.add(code)
        ordered.append(row)
    for row in reversed(ordered):
        err = row.get("error") or ""
        lines.append(f"{row['adapter']:<24} {row['status']:<18} {row['rows_written']:>6} {err}")
    lines.append("")
    lines.append(DISCREPANCIES_FILENAME)
    if discrepancies is None:
        path = Path(DISCREPANCIES_FILENAME)
        discrepancies = path.read_text(encoding="utf-8") if path.is_file() else "(missing)"
    lines.append(discrepancies.rstrip())
    return "\n".join(lines) + "\n"


def _lodes_readout(observations: list[dict[str, Any]]) -> list[str]:
    """Top workplace vs resident sectors. Divergence is the tenant employment base."""
    work_total: Decimal | None = None
    home_total: Decimal | None = None
    wac: list[tuple[str, Decimal]] = []
    rac: list[tuple[str, Decimal]] = []
    ratio: str | None = None
    rac_hhi: str | None = None
    for obs in observations:
        code = str(obs.get("metric_code", ""))
        if code == "lodes_jobs_at_work" and obs.get("value") is not None:
            work_total = Decimal(str(obs["value"]))
        elif code == "lodes_jobs_at_home" and obs.get("value") is not None:
            home_total = Decimal(str(obs["value"]))
        elif code == "lodes_jobs_by_naics" and obs.get("value") is not None and obs.get("value_text"):
            wac.append((str(obs["value_text"]), Decimal(str(obs["value"]))))
        elif code == "lodes_residents_by_naics" and obs.get("value") is not None and obs.get("value_text"):
            rac.append((str(obs["value_text"]), Decimal(str(obs["value"]))))
        elif code == "inflow_outflow_job_ratio" and obs.get("value") is not None:
            ratio = str(obs["value"])
        elif code == "emp_sector_hhi_rac" and obs.get("value") is not None:
            rac_hhi = str(obs["value"])
    if work_total is None and home_total is None:
        return []
    wac.sort(key=lambda item: item[1], reverse=True)
    rac.sort(key=lambda item: item[1], reverse=True)
    lines = ["LODES READOUT (workplace vs residents, top 8 NAICS sectors)"]
    if work_total is not None:
        lines.append(f"jobs at work (WAC C000): {work_total}")
    if home_total is not None:
        lines.append(f"jobs held by residents (RAC C000): {home_total}")
    if ratio is not None:
        lines.append(f"inflow_outflow_job_ratio (WAC/RAC): {ratio}")
    if rac_hhi is not None:
        lines.append(f"emp_sector_hhi_rac: {rac_hhi}")
    lines.append(
        f"{'rank':<5} {'naics':<8} {'WAC jobs':>12} {'WAC share':>10} "
        f"{'RAC jobs':>12} {'RAC share':>10} sector"
    )
    wac_top = wac[:LODES_TOP_SECTORS]
    rac_by = {code: value for code, value in rac}
    wac_denom = work_total if work_total and work_total > 0 else Decimal("1")
    rac_denom = home_total if home_total and home_total > 0 else Decimal("1")
    # Union of top-8 WAC and top-8 RAC, ranked by WAC then fill RAC-only.
    seen: set[str] = set()
    ordered: list[str] = []
    for code, _value in wac_top:
        ordered.append(code)
        seen.add(code)
    for code, _value in rac[:LODES_TOP_SECTORS]:
        if code not in seen:
            ordered.append(code)
            seen.add(code)
    for i, code in enumerate(ordered, start=1):
        w_jobs = next((value for c, value in wac if c == code), Decimal("0"))
        r_jobs = rac_by.get(code, Decimal("0"))
        label = NAICS_SECTOR_LABELS.get(code, code)
        lines.append(
            f"{i:<5} {code:<8} {w_jobs:>12} {_share(w_jobs, wac_denom):>10} "
            f"{r_jobs:>12} {_share(r_jobs, rac_denom):>10} {label}"
        )
    return lines


def _share(part: Decimal, whole: Decimal) -> str:
    if whole <= 0:
        return ""
    return f"{(part / whole) * Decimal('100'):.1f}%"


def _observation_sections(
    observations: list[dict[str, Any]],
    *,
    subject_address: str | None = None,
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Rings are the answer; tract is local; county is context."""
    ring_order = [f"{miles}mi" for miles in RING_MILES]
    by_ring: dict[str, list[dict[str, Any]]] = {code: [] for code in ring_order}
    tracts: list[dict[str, Any]] = []
    county: list[dict[str, Any]] = []
    other: list[dict[str, Any]] = []
    wanted = normalize_address(subject_address) if subject_address else None
    for obs in observations:
        geo_type = str(obs.get("geo_type", ""))
        geo_code = str(obs.get("geo_code", ""))
        if geo_type == "ring":
            tagged = obs.get("subject_address")
            if wanted and (not tagged or normalize_address(str(tagged)) != wanted):
                continue
            by_ring.setdefault(geo_code, []).append(obs)
        elif geo_type == "tract":
            tracts.append(obs)
        elif geo_type == "county":
            county.append(obs)
        else:
            other.append(obs)
    sections: list[tuple[str, list[dict[str, Any]]]] = []
    ring_rows: list[dict[str, Any]] = []
    for code in ring_order:
        ring_rows.extend(by_ring.get(code, []))
    extra_rings = [code for code in by_ring if code not in ring_order]
    for code in extra_rings:
        ring_rows.extend(by_ring[code])
    if ring_rows:
        sections.append(("RING TABLES (subject answer)", ring_rows))
    if tracts:
        sections.append(("TRACT TABLE", tracts))
    if county:
        sections.append(("COUNTY CONTEXT", county))
    if other:
        sections.append(("OTHER GEOS", other))
    return sections
