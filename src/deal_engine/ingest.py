"""Market ingest orchestrator. Never marks SUCCESS without at least one written row."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.adapters import create_registry
from deal_engine.adapters.contract import adapter_provides, missing_provides
from deal_engine.adapters.protocol import Adapter
from deal_engine.constants import DISCREPANCIES_FILENAME
from deal_engine.db.engine import apply_schema, make_engine
from deal_engine.db.writer import (
    finish_adapter_run,
    persist_geo_key_set,
    persist_snapshot,
    register_catalog,
    start_adapter_run,
    write_observations,
)
from deal_engine.errors import AdapterBlockedError, CredentialRequiredError, DealEngineError
from deal_engine.features.compute import compute_derived
from deal_engine.features.definitions import DERIVED_METRICS, DERIVED_SOURCE
from deal_engine.geo.resolver import resolve_address
from deal_engine.http_client import build_client
from deal_engine.markets import load_market
from deal_engine.settings import Settings, get_settings, missing_production_credentials
from deal_engine.types import GeoKeySet, MarketConfig, Observation

log = structlog.get_logger(__name__)


def _write_discrepancies(markdown: str) -> None:
    Path(DISCREPANCIES_FILENAME).write_text(markdown, encoding="utf-8")


@dataclass
class AdapterRunSummary:
    adapter: str
    status: str
    rows_written: int
    error: str | None = None


@dataclass
class IngestSummary:
    market_id: str
    geo: dict[str, Any]
    runs: list[AdapterRunSummary] = field(default_factory=list)
    derived_rows: int = 0
    derived_gaps: list[str] = field(default_factory=list)
    run_status: str = "FAILED"
    missing_credentials: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "market_id": self.market_id,
            "geo": self.geo,
            "run_status": self.run_status,
            "missing_credentials": self.missing_credentials,
            "runs": [
                {
                    "adapter": r.adapter,
                    "status": r.status,
                    "rows_written": r.rows_written,
                    "error": r.error,
                }
                for r in self.runs
            ],
            "derived_rows": self.derived_rows,
            "derived_gaps": self.derived_gaps,
        }


def overall_run_status(*, missing_credentials: Sequence[str], adapter_statuses: Sequence[str]) -> str:
    """FAILED wins; otherwise missing production credentials degrade the run."""
    if any(status == "FAILED" for status in adapter_statuses):
        return "FAILED"
    if missing_credentials:
        return "DEGRADED"
    return "SUCCESS"


async def ingest_market(
    market_id: str,
    *,
    adapter_codes: list[str] | None = None,
    engine: AsyncEngine | None = None,
    client: httpx.AsyncClient | None = None,
    settings: Settings | None = None,
    apply: bool = True,
    address: str | None = None,
    on_event: Callable[[str, str, str, str | None], None] | None = None,
) -> IngestSummary:
    cfg = settings or get_settings()
    try:
        market = load_market(market_id)
    except FileNotFoundError:
        market = MarketConfig(
            id=market_id,
            name=address or market_id,
            state_name="Unknown",
            state_fips="00",
            county_name="Unknown",
            county_fips="00000",
            cbsa="00000",
            seed_address=address or "",
        )
    owns_engine = engine is None
    owns_client = client is None
    db = engine or make_engine(settings=cfg)
    http = client or build_client()
    try:
        if apply:
            await apply_schema(db)
        registry = create_registry(http, settings=cfg)
        selected: list[Adapter]
        if adapter_codes:
            selected = [registry.get(code) for code in adapter_codes]
        else:
            selected = registry.all()

        geo = await resolve_address(http, address or market.seed_address)
        if market.place_geoid:
            geo = geo.model_copy(update={"market_place": market.place_geoid})
        summary = IngestSummary(market_id=market.id, geo=geo.model_dump())

        async with db.begin() as conn:
            await persist_geo_key_set(conn, geo)
            await persist_snapshot(conn, market.id, geo)
            sources = [*registry.sources(), DERIVED_SOURCE]
            metrics = [*registry.metrics(), *DERIVED_METRICS]
            source_ids, metric_ids = await register_catalog(conn, sources, metrics)

            for adapter in selected:
                run_id = await start_adapter_run(conn, adapter.code, market.id)
                rows_written = 0
                status = "FAILED"
                error: str | None = None
                try:
                    smoke = await adapter.smoke_test()
                    if smoke.status in {"BLOCKED_EXTERNAL", "BLOCKED_CONFIG", "UNFINISHED"}:
                        status = smoke.status
                        error = smoke.detail
                    elif not smoke.ok:
                        status = "FAILED"
                        error = smoke.detail
                    else:
                        rows_written, written_codes = await write_observations(
                            conn,
                            adapter.fetch(geo, None),
                            source_id=source_ids[adapter.code],
                            metric_ids=metric_ids,
                        )
                        if rows_written == 0:
                            status = "FAILED"
                            error = "HTTP path succeeded but produced zero observations"
                        else:
                            missing = missing_provides(adapter_provides(adapter), written_codes)
                            if missing:
                                status = "PARTIAL"
                                error = f"missing: {','.join(missing)}"
                            else:
                                status = "SUCCESS"
                except CredentialRequiredError as exc:
                    status = exc.status
                    error = str(exc)
                except AdapterBlockedError as exc:
                    status = exc.status
                    error = str(exc)
                except (DealEngineError, httpx.HTTPError, ValueError) as exc:
                    status = "FAILED"
                    error = str(exc)
                    log.exception("adapter_failed", adapter=adapter.code)
                await finish_adapter_run(
                    conn,
                    run_id,
                    status=status,
                    rows_written=rows_written,
                    error=error,
                )
                summary.runs.append(
                    AdapterRunSummary(
                        adapter=adapter.code,
                        status=status,
                        rows_written=rows_written,
                        error=error,
                    )
                )
                if on_event is not None:
                    on_event(f"INGEST_{adapter.code.upper()}", adapter.code, status, error)
                markdown = getattr(adapter, "discrepancy_markdown", None)
                if isinstance(markdown, str) and markdown:
                    _write_discrepancies(markdown)

            missing = missing_production_credentials(cfg)
            summary.missing_credentials = missing
            cred_status = "DEGRADED" if missing else "SUCCESS"
            cred_error = ",".join(missing) if missing else None
            cred_run_id = await start_adapter_run(conn, "credentials", market.id)
            await finish_adapter_run(
                conn,
                cred_run_id,
                status=cred_status,
                rows_written=0,
                error=cred_error,
            )
            summary.run_status = overall_run_status(
                missing_credentials=missing,
                adapter_statuses=[run.status for run in summary.runs],
            )

            stored = await _load_observations_for_derived(conn, geo)
            derived_count, _ = await write_observations(
                conn,
                compute_derived(geo, stored),
                source_id=source_ids[DERIVED_SOURCE.code],
                metric_ids=metric_ids,
            )
            summary.derived_rows = derived_count
        return summary
    finally:
        if owns_client:
            await http.aclose()
        if owns_engine:
            await db.dispose()


async def _load_observations_for_derived(
    conn: Any,
    geo: GeoKeySet,
) -> list[Observation]:
    """Load current-store rows needed by the derived-feature layer.

    Kept as a typed list of Observation so the feature layer never sees raw SQL.
    """
    from sqlalchemy import and_, or_, select

    from deal_engine.db.tables import geography, metric, observation, source

    pair_codes = [p[1] for p in geo.pairs()]
    stmt = (
        select(
            geography.c.geo_type,
            geography.c.geo_code,
            geography.c.name,
            metric.c.code,
            observation.c.period_start,
            observation.c.period_end,
            observation.c.value,
            observation.c.value_text,
            observation.c.vintage,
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
        .where(
            or_(
                geography.c.geo_code.in_(pair_codes),
                geography.c.geo_type.in_(("ring", "nation")),
                and_(
                    geography.c.geo_type == "tract",
                    geography.c.geo_code.startswith(geo.county),
                ),
            )
        )
    )
    result = await conn.execute(stmt)
    rows: list[Observation] = []
    for rec in result.all():
        rows.append(
            Observation(
                geo_type=rec.geo_type,
                geo_code=rec.geo_code,
                geo_name=rec.name,
                metric_code=rec.code,
                period_start=rec.period_start,
                period_end=rec.period_end,
                value=rec.value,
                value_text=rec.value_text,
                vintage=rec.vintage or "",
                retrieval_url=rec.retrieval_url,
                quality_flag=rec.quality_flag,
                moe=rec.moe,
                subject_address=rec.subject_address or (geo.address if rec.geo_type == "ring" else None),
            )
        )
    return rows
