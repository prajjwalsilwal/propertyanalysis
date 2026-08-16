"""MOE intervals must gate every comparison; CV>30% suppresses."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from deal_engine.features.compute import compute_derived
from deal_engine.readout.stats import (
    coefficient_of_variation,
    format_with_moe,
    significantly_different,
    wide_moe,
)
from deal_engine.types import GeoKeySet, Observation


def test_overlapping_intervals_are_not_significantly_different() -> None:
    assert not significantly_different(Decimal("100"), Decimal("20"), Decimal("110"), Decimal("15"))


def test_separated_intervals_are_significantly_different() -> None:
    assert significantly_different(Decimal("100"), Decimal("5"), Decimal("200"), Decimal("5"))


def test_missing_moe_treated_as_zero() -> None:
    assert significantly_different(Decimal("100"), None, Decimal("101"), None)
    assert not significantly_different(Decimal("100"), None, Decimal("100"), None)


def test_wide_moe_uses_cv_over_30_percent() -> None:
    # CV = (MOE/1.645)/est. For est=100, CV>0.30 ⇒ MOE > 49.35
    assert wide_moe(Decimal("100"), Decimal("50"))
    assert not wide_moe(Decimal("100"), Decimal("40"))
    # Old 15% MOE/estimate rule must not flag this (MOE/est=0.20, CV≈12%)
    assert not wide_moe(Decimal("100"), Decimal("20"))


def test_format_with_moe_renders_plus_minus_or_suppresses() -> None:
    assert format_with_moe(Decimal("100"), Decimal("10")) == "100 ± 10"
    text = format_with_moe(Decimal("100"), Decimal("60"))
    assert "suppressed" in text
    assert "CV" in text


@pytest.mark.asyncio
async def test_tract_rent_burden_carries_propagated_moe() -> None:
    geo = GeoKeySet(
        address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        matched_address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        state="22",
        county="22019",
        tract="22019003300",
        lat=30.2,
        lon=-93.3,
        names={"county": "Calcasieu"},
        retrieval_url="https://example.test/geo",
        retrieved_at_iso="2026-08-15T00:00:00+00:00",
    )
    start, end = date(2019, 1, 1), date(2023, 12, 31)
    base = dict(
        geo_type="tract",
        geo_code="22019003300",
        geo_name="22019003300",
        period_start=start,
        period_end=end,
        vintage="acs5_2023",
        retrieval_url="https://example.test/acs",
    )
    inputs = [
        Observation(metric_code="acs_rent_burden_universe", value=Decimal("400"), moe=Decimal("40"), **base),
        Observation(metric_code="acs_rent_burden_not_computed", value=Decimal("20"), moe=Decimal("5"), **base),
        Observation(metric_code="acs_rent_burden_30_34", value=Decimal("40"), moe=Decimal("8"), **base),
        Observation(metric_code="acs_rent_burden_35_39", value=Decimal("30"), moe=Decimal("6"), **base),
        Observation(metric_code="acs_rent_burden_40_49", value=Decimal("50"), moe=Decimal("10"), **base),
        Observation(metric_code="acs_rent_burden_50_plus", value=Decimal("80"), moe=Decimal("12"), **base),
    ]
    derived = [obs async for obs in compute_derived(geo, inputs)]
    burden = next(o for o in derived if o.metric_code == "rent_burden_gt30" and o.geo_type == "tract")
    assert burden.value is not None
    assert burden.moe is not None
    assert burden.moe > 0
    # Appendix-style cell: estimate ± MOE (or suppress reason).
    cell = format_with_moe(burden.value, burden.moe)
    assert "±" in cell or "suppressed" in cell
    cv = coefficient_of_variation(burden.value, burden.moe)
    assert cv is not None
