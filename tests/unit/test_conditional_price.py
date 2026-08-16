"""INDICATIVE_ONLY still emits a conditional price range with named constraints."""

from __future__ import annotations

from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.solver import CONDITIONAL_ON, conditional_price_range


def test_zero_verified_financials_still_yields_conditional_range() -> None:
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    result = underwrite(deal)
    assert result.mode == "INDICATIVE_ONLY"
    assert result.conditional_on == list(CONDITIONAL_ON)
    assert result.conditional_price_low is not None
    assert result.conditional_price_high is not None
    assert result.conditional_price_low <= result.conditional_price_high
    assert result.binding_constraint_low
    assert result.binding_constraint_high
    assert result.max_supportable_price is not None
    assert result.call_sentence
    assert "T-12" in result.call_sentence
    assert "not a buy recommendation" in result.call_sentence.lower()


def test_conditional_price_range_helper_names_constraints() -> None:
    span = conditional_price_range(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert span["conditional_on"] == list(CONDITIONAL_ON)
    assert span["low"] is not None
    assert span["high"] is not None
    assert span["binding_constraint_low"]
    assert span["binding_constraint_high"]
