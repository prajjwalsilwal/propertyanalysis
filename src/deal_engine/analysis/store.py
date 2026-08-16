"""One-button analysis: persist every run, stream progress, never kill on one adapter."""

from __future__ import annotations

import uuid

from deal_engine.analysis.types import AnalysisRecord, AnalysisStatus, now_iso

_ANALYSES: dict[str, AnalysisRecord] = {}


def reset_analyses() -> None:
    _ANALYSES.clear()


def create_analysis(
    *,
    address: str,
    units: int | None = None,
    year_built: int | None = None,
    asking_price: str | None = None,
    in_place_rent_2br: str | None = None,
    current_occupancy: str | None = None,
    hold_years: int | None = None,
) -> AnalysisRecord:
    rec = AnalysisRecord(
        analysis_id=str(uuid.uuid4()),
        status=AnalysisStatus.QUEUED,
        address=address,
        units=units,
        year_built=year_built,
        asking_price=asking_price,
        in_place_rent_2br=in_place_rent_2br,
        current_occupancy=current_occupancy,
        hold_years=hold_years,
        created_at=now_iso(),
        events=[],
    )
    _ANALYSES[rec.analysis_id] = rec
    return rec


def get_analysis(analysis_id: str) -> AnalysisRecord | None:
    return _ANALYSES.get(analysis_id)


def list_analyses() -> list[AnalysisRecord]:
    return sorted(_ANALYSES.values(), key=lambda r: r.created_at, reverse=True)


def put_analysis(rec: AnalysisRecord) -> AnalysisRecord:
    _ANALYSES[rec.analysis_id] = rec
    return rec


def emit(rec: AnalysisRecord, stage: str, label: str, status: str, *, detail: str | None = None) -> None:
    from datetime import UTC, datetime

    started = datetime.fromisoformat(rec.created_at)
    elapsed_ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
    rec.events.append(
        {
            "stage": stage,
            "label": label,
            "status": status,
            "elapsed_ms": elapsed_ms,
            "detail": detail,
            "at": now_iso(),
        }
    )
    put_analysis(rec)
