from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from typing import Literal, Protocol, runtime_checkable

from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef


@runtime_checkable
class Adapter(Protocol):
    code: str
    tier: Literal["A", "B", "C", "D"]
    supported_geo_types: frozenset[str]
    metrics: Sequence[MetricDef]
    source: SourceDef

    async def smoke_test(self) -> SmokeResult: ...

    def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]: ...
