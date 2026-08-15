"""Underwrite emits hold-period returns used by the solver and the deal page."""

from __future__ import annotations

from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.engine import underwrite


def test_underwrite_emits_irr_em_and_annual_coc() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert result.levered_irr is not None
    assert result.unlevered_irr is not None
    assert result.equity_multiple > 0
    assert result.peak_equity > 0
    assert len(result.coc) == 3
    assert result.debt_yield_current > 0
    assert result.debt_yield_stabilized > 0
