"""Analysis record types."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AnalysisStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"


class AnalysisRecord(BaseModel):
    model_config = ConfigDict()

    analysis_id: str
    status: AnalysisStatus
    address: str
    units: int | None = None
    year_built: int | None = None
    asking_price: str | None = None
    created_at: str
    events: list[dict[str, Any]] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None
    parcel_facts: list[dict[str, Any]] = Field(default_factory=list)
    comps: list[dict[str, Any]] = Field(default_factory=list)
    comp_surveys: list[dict[str, Any]] = Field(default_factory=list)
    in_place_rent_2br: str | None = None
    current_occupancy: str | None = None
    hold_years: int | None = None


def now_iso() -> str:
    return datetime.now(UTC).isoformat()
