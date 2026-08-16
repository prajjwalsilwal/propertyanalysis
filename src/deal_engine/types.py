from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MetricDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    unit: str
    description: str
    is_derived: bool = False


class SourceDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    tier: Literal["A", "B", "C", "D"]
    base_url: str
    cadence: str
    typical_lag_days: int


class Observation(BaseModel):
    """One sourced data point. retrieval_url and vintage are required — no orphan numbers."""

    geo_type: str
    geo_code: str
    metric_code: str
    period_start: date
    period_end: date
    value: Decimal | None = None
    value_text: str | None = None
    vintage: str
    retrieval_url: str
    quality_flag: str | None = None
    moe: Decimal | None = None
    geo_name: str | None = None
    subject_address: str | None = None

    @field_validator("retrieval_url")
    @classmethod
    def url_must_be_absolute(cls, value: str) -> str:
        if not (value.startswith("http://") or value.startswith("https://")):
            msg = "retrieval_url must be an absolute http(s) URL"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def ring_requires_subject_address(self) -> Observation:
        if self.geo_type == "ring" and not (self.subject_address and self.subject_address.strip()):
            msg = "ring-scoped observations require subject_address"
            raise ValueError(msg)
        return self


class GeoKeySet(BaseModel):
    """Resolved geography keys for a subject address."""

    address: str
    matched_address: str
    lat: float
    lon: float
    state: str
    county: str
    place: str | None = None
    tract: str | None = None
    block: str | None = None
    cbsa: str | None = None
    zcta: str | None = None
    school_district: str | None = None
    market_place: str | None = None
    names: dict[str, str] = Field(default_factory=dict)
    retrieval_url: str
    retrieved_at_iso: str

    def pairs(self) -> list[tuple[str, str, str | None]]:
        """Return (geo_type, geo_code, name) for every populated key."""
        items: list[tuple[str, str, str | None]] = [
            ("state", self.state, self.names.get("state")),
            ("county", self.county, self.names.get("county")),
        ]
        optional: Sequence[tuple[str, str | None]] = (
            ("place", self.place),
            ("tract", self.tract),
            ("block", self.block),
            ("cbsa", self.cbsa),
            ("zcta", self.zcta),
            ("school_district", self.school_district),
        )
        for geo_type, code in optional:
            if code:
                items.append((geo_type, code, self.names.get(geo_type)))
        return items


class SmokeResult(BaseModel):
    ok: bool
    status: Literal["SUCCESS", "BLOCKED_EXTERNAL", "BLOCKED_CONFIG", "UNFINISHED", "FAILED", "PARTIAL"]
    detail: str
    http_status: int | None = None
    missing: list[str] | None = None


class MarketConfig(BaseModel):
    id: str
    name: str
    state_name: str
    state_fips: str
    county_name: str
    county_fips: str
    cbsa: str
    seed_address: str
    place_geoid: str | None = None
