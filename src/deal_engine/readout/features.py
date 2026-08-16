"""Feature lookup for readout. Ring values never fall back to tract or county."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from deal_engine.geo.state_fips import state_abbr_from_fips


@dataclass
class FeatureBag:
    rows: list[dict[str, Any]]
    subject_address: str
    tract: str
    county: str
    ring: str = "1mi"
    state: str = "XX"
    _index: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    _series: dict[tuple[str, str, str], list[dict[str, Any]]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state in {"", "XX"} and len(self.county) >= 2 and self.county[:2].isdigit():
            self.state = state_abbr_from_fips(self.county[:2])
        self.reindex()

    def reindex(self) -> None:
        self._index = {}
        self._series = {}
        for row in self.rows:
            key = (str(row["metric_code"]), str(row["geo_type"]), str(row["geo_code"]))
            self._index[key] = row
            self._series.setdefault(key, []).append(row)

    def get(self, metric: str, geo_type: str, geo_code: str) -> Decimal | None:
        row = self._index.get((metric, geo_type, geo_code))
        if row is None or row.get("value") is None:
            return None
        try:
            return Decimal(str(row["value"]))
        except Exception:
            return None

    def moe(self, metric: str, geo_type: str, geo_code: str) -> Decimal | None:
        row = self._index.get((metric, geo_type, geo_code))
        if row is None or row.get("moe") in (None, ""):
            return None
        return Decimal(str(row["moe"]))

    def row(self, metric: str, geo_type: str, geo_code: str) -> dict[str, Any] | None:
        return self._index.get((metric, geo_type, geo_code))

    def series(self, metric: str, geo_type: str, geo_code: str) -> list[dict[str, Any]]:
        return list(self._series.get((metric, geo_type, geo_code), []))

    def ring_get(self, metric: str) -> Decimal | None:
        return self.get(metric, "ring", self.ring)

    def tract_get(self, metric: str) -> Decimal | None:
        return self.get(metric, "tract", self.tract)

    def county_get(self, metric: str) -> Decimal | None:
        value = self.get(metric, "county", self.county)
        if value is not None:
            return value
        aliases = {
            "hud_fmr_2br": "fmr_2br",
            "fmr_2br": "hud_fmr_2br",
            "hud_fmr_0br": "fmr_0br",
            "hud_fmr_1br": "fmr_1br",
            "hud_fmr_3br": "fmr_3br",
            "hud_fmr_4br": "fmr_4br",
        }
        alias = aliases.get(metric)
        if alias is None:
            return None
        return self.get(alias, "county", self.county)

    def parcel_get(self, metric: str) -> Decimal | None:
        return self.get(metric, "parcel", "subject")

    def parcel_text(self, metric: str) -> str | None:
        return self.text(metric, "parcel", "subject")

    def text(self, metric: str, geo_type: str, geo_code: str) -> str | None:
        row = self._index.get((metric, geo_type, geo_code))
        if row is None:
            return None
        raw = row.get("value_text") or row.get("value")
        if raw is None:
            return None
        return str(raw)
