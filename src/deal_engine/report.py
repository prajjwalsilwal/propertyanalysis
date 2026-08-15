"""Market profile report: every number carries source URL and timestamp."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.adapters import create_registry
from deal_engine.completeness import completeness
from deal_engine.db.engine import make_engine
from deal_engine.db.tables import geography, metric, observation, source
from deal_engine.http_client import build_client
from deal_engine.settings import Settings, get_settings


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
                    }
                )
            complete = await completeness(conn, registry, market_id=market_id)
        return {
            "market_id": market_id,
            "observation_count": len(observations),
            "observations": observations,
            "completeness": complete,
        }
    finally:
        await http.aclose()
        if owns:
            await db.dispose()


def write_report(report: dict[str, Any], path: Path) -> None:
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
