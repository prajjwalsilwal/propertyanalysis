from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from deal_engine.features.compute import compute_derived
from deal_engine.types import GeoKeySet, Observation


def _acs(geo: GeoKeySet, code: str, value: str) -> Observation:
    return Observation(
        geo_type="county",
        geo_code=geo.county,
        metric_code=code,
        period_start=date(2019, 1, 1),
        period_end=date(2023, 12, 31),
        value=Decimal(value),
        vintage="acs5_2023",
        retrieval_url="https://api.census.gov/data/2023/acs/acs5",
    )


@pytest.mark.asyncio
async def test_derived_not_written_when_inputs_missing(sulphur_geo: GeoKeySet) -> None:
    rows = [obs async for obs in compute_derived(sulphur_geo, [])]
    assert rows == []


@pytest.mark.asyncio
async def test_renter_share_from_acs(sulphur_geo: GeoKeySet) -> None:
    store = [
        _acs(sulphur_geo, "acs_occupied_units", "1000"),
        _acs(sulphur_geo, "acs_renter_occupied", "400"),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    share = next(obs for obs in rows if obs.metric_code == "renter_share")
    assert share.value == Decimal("0.4")
    assert share.retrieval_url.startswith("https://deal-engine.invalid/features/")
