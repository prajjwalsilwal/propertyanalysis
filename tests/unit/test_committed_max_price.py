"""A fully verified deal emits a max supportable price; Peppermill does not."""

from __future__ import annotations

from tests.fixtures.peppermill_deal import peppermill_deal
from tests.unit.test_solver_properties import _verified_deal

from deal_engine.underwrite.engine import underwrite


def test_peppermill_underwrite_does_not_emit_max_price() -> None:
    result = underwrite(peppermill_deal())
    assert result.mode == "INDICATIVE_ONLY"
    assert result.max_supportable_price is None


def test_committed_deal_emits_max_supportable_price() -> None:
    result = underwrite(_verified_deal())
    assert result.mode == "COMMITTED"
    assert result.max_supportable_price is not None
    assert result.binding_constraint is not None
    assert result.scenarios
    assert len(result.scenarios) == 5
