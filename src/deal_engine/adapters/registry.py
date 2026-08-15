from __future__ import annotations

from collections.abc import Sequence

from deal_engine.adapters.protocol import Adapter
from deal_engine.types import MetricDef, SourceDef


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, Adapter] = {}

    def register(self, adapter: Adapter) -> None:
        if adapter.code in self._adapters:
            msg = f"duplicate adapter code: {adapter.code}"
            raise ValueError(msg)
        self._adapters[adapter.code] = adapter

    def get(self, code: str) -> Adapter:
        return self._adapters[code]

    def all(self) -> list[Adapter]:
        return [self._adapters[k] for k in sorted(self._adapters)]

    def sources(self) -> list[SourceDef]:
        return [a.source for a in self.all()]

    def metrics(self) -> list[MetricDef]:
        seen: dict[str, MetricDef] = {}
        for adapter in self.all():
            for spec in adapter.metrics:
                existing = seen.get(spec.code)
                if existing is not None and existing != spec:
                    msg = f"metric code collision: {spec.code}"
                    raise ValueError(msg)
                seen[spec.code] = spec
        return list(seen.values())

    def declared_metric_codes(self) -> frozenset[str]:
        return frozenset(m.code for m in self.metrics())


def build_registry(adapters: Sequence[Adapter]) -> AdapterRegistry:
    registry = AdapterRegistry()
    for adapter in adapters:
        registry.register(adapter)
    return registry
