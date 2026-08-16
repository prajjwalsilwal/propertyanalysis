"""MOE intervals must gate every comparison."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.readout.stats import significantly_different, wide_moe


def test_overlapping_intervals_are_not_significantly_different() -> None:
    assert not significantly_different(Decimal("100"), Decimal("20"), Decimal("110"), Decimal("15"))


def test_separated_intervals_are_significantly_different() -> None:
    assert significantly_different(Decimal("100"), Decimal("5"), Decimal("200"), Decimal("5"))


def test_missing_moe_treated_as_zero() -> None:
    assert significantly_different(Decimal("100"), None, Decimal("101"), None)
    assert not significantly_different(Decimal("100"), None, Decimal("100"), None)


def test_wide_moe_flag_at_15_percent() -> None:
    assert wide_moe(Decimal("100"), Decimal("20"))
    assert not wide_moe(Decimal("100"), Decimal("10"))
