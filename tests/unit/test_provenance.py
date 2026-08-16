"""P1-P5 provenance rules."""

from __future__ import annotations

from datetime import date

import pytest
from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.provenance import InputStatus, assumed, promote, verified
from deal_engine.underwrite.solver import max_supportable_price


def test_p1_peppermill_is_indicative_only_and_names_blockers() -> None:
    result = underwrite(peppermill_deal())
    assert result.mode == "INDICATIVE_ONLY"
    assert "current_egi" in result.blocking_unverified
    assert "opex_line_items" in result.blocking_unverified
    assert "current_occupancy" in result.blocking_unverified
    price, reason = max_supportable_price(peppermill_deal())
    assert price is not None
    assert reason is not None
    assert reason != "unverified_inputs"


def test_p3_fresh_deal_recommendation_is_assumptions_only() -> None:
    result = underwrite(peppermill_deal(fresh=True))
    assert result.recommendation == "WATCH (ASSUMPTIONS ONLY — 0 of 14 inputs verified)"


def test_p5_status_does_not_increase_without_source() -> None:
    field = assumed(100)
    with pytest.raises(ValueError, match="source"):
        promote(field, status=InputStatus.VERIFIED, source="", as_of=date(2026, 8, 15), entered_by="x")
    raised = promote(
        field,
        status=InputStatus.VERIFIED,
        source="rent roll",
        as_of=date(2026, 8, 1),
        entered_by="analyst",
    )
    assert raised.status is InputStatus.VERIFIED
    down = promote(
        raised,
        status=InputStatus.ASSUMED,
        source="retracted",
        as_of=date(2026, 8, 15),
        entered_by="analyst",
    )
    assert down.status is InputStatus.ASSUMED


def test_verified_requires_source_and_date() -> None:
    with pytest.raises(ValueError, match="source"):
        verified(1, source="", as_of=date(2026, 1, 1))
