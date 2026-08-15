"""Monte Carlo percentiles are ordered; tornado ranking is populated."""

from __future__ import annotations

from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.monte_carlo import monte_carlo


def test_monte_carlo_percentiles_and_tornado() -> None:
    out = monte_carlo(peppermill_deal(justified_opex=True, loan_type="BANK"), runs=64, seed=7)
    assert out["irr"]["p10"] <= out["irr"]["p50"] <= out["irr"]["p90"]
    assert out["em"]["p10"] <= out["em"]["p50"] <= out["em"]["p90"]
    assert out["dscr_min"]["p10"] <= out["dscr_min"]["p50"] <= out["dscr_min"]["p90"]
    assert 0 <= out["probability_of_clearing_hurdle"] <= 1
    assert out["tornado"]
    assert out["tornado"][0]["factor"]
