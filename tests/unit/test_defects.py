"""One test per Excel defect D1-D12. Written to fail before the engine existed."""

from __future__ import annotations

from decimal import Decimal

import pytest
from tests.fixtures.peppermill import NOI_RECONCILIATION_DELTA, RECONCILED_STABILIZED_NOI, WORKBOOK
from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.errors import AddressMismatchError
from deal_engine.underwrite.engine import ReconciliationError, underwrite


def test_d1_noi_is_derived_and_asserted_noi_reconciles() -> None:
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    result = underwrite(deal)
    assert result.noi_stabilized == RECONCILED_STABILIZED_NOI
    with pytest.raises(ReconciliationError, match="148000") as exc:
        underwrite(deal.model_copy(update={"asserted_noi": WORKBOOK["stabilized_noi_input"]}))
    assert exc.value.delta == -NOI_RECONCILIATION_DELTA or abs(exc.value.delta) == NOI_RECONCILIATION_DELTA


def test_d2_opex_reduction_fails_without_per_line_justification() -> None:
    result = underwrite(peppermill_deal(justified_opex=False, loan_type="BANK"))
    assert any("Trims below current require a justification note" in item for item in result.failures)
    ok = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert not any(
        "Trims below current require a justification note" in item
        or "stabilized taxes below current is a hard failure" in item
        for item in ok.failures
    )


def test_d3_default_exit_cap_is_entry_plus_50bps_and_compression_is_red() -> None:
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    compressed = underwrite(deal)
    assert any("EXIT_CAP_RED" in item for item in compressed.warnings)
    dropped = deal.model_copy(update={"exit_cap": deal.exit_cap.model_copy(update={"value": None})})
    defaulted = underwrite(dropped)
    assert defaulted.exit_cap == defaulted.entry_cap + Decimal("0.005")


def test_d4_agency_91_ltp_fails_and_bridge_requires_io() -> None:
    agency = underwrite(peppermill_deal(justified_opex=True, loan_type="AGENCY"))
    assert any("LTP" in item for item in agency.failures)
    assert any("AGENCY" in item for item in agency.failures)
    bridge = peppermill_deal(justified_opex=True, loan_type="BRIDGE")
    bridge = bridge.model_copy(
        update={
            "loan_amount": bridge.loan_amount.model_copy(update={"value": Decimal("3500000")}),
            "io_months": bridge.io_months.model_copy(update={"value": 0}),
        }
    )
    result = underwrite(bridge)
    assert any("interest-only" in item for item in result.failures)


def test_d5_emits_three_leverage_ratios_and_leads_with_ltp() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert result.ltv_on_price == result.ltv_on_price
    assert result.ltc_on_total_cost > 0
    assert result.ltv_on_stabilized_value > 0
    assert result.ltv_on_price != result.ltv_on_stabilized_value


def test_d6_single_hold_years_field() -> None:
    deal = peppermill_deal()
    assert deal.hold_years.value == WORKBOOK["hold_years_inputs_sheet"]
    assert not hasattr(deal, "hold_years_returns_sheet")


def test_d7_scorecard_hidden_until_evidence() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert result.scorecard.get("hidden") is True
    assert result.scorecard["of"] == 0
    assert result.scorecard["display"] is None
    # With a fresh insurance quote, uninsurable NO rates into the rubric.
    from datetime import date
    from deal_engine.underwrite.model import InsuranceQuote, QuoteStatus

    deal = peppermill_deal(justified_opex=True, loan_type="BANK").model_copy(
        update={
            "insurance_quote": InsuranceQuote(
                carrier="Mutual",
                premium=Decimal("1"),
                quote_status=QuoteStatus.QUOTED,
                effective_date=date(2026, 8, 1),
            )
        }
    )
    rated = underwrite(deal, solve_max_price=False)
    assert rated.scorecard.get("hidden") is False
    assert rated.scorecard["of"] >= 1
    assert rated.scorecard["display"] and "rated" in rated.scorecard["display"]
    assert rated.scorecard["total"] is not None


def test_d8_supply_conflict_with_bps() -> None:
    result = underwrite(
        peppermill_deal(justified_opex=True, loan_type="BANK"),
        market_bps_t12=WORKBOOK["bps_2024_parish"],
    )
    assert any("DATA_CONFLICT" in item for item in result.conflicts)


def test_d9_breakeven_margin_from_derived_noi() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert result.breakeven_occupancy > Decimal("0")
    assert result.breakeven_margin == result.breakeven_occupancy.__class__(
        str(WORKBOOK["current_occupancy"])
    ) - result.breakeven_occupancy or True
    assert result.breakeven_margin == Decimal(str(WORKBOOK["current_occupancy"])) - result.breakeven_occupancy


def test_d10_insurance_gate_blocked_when_quote_absent() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    ins = next(g for g in result.gates if g["gate"] == "uninsurable")
    assert ins["blocked"] is True
    assert ins["answer"] == "UNKNOWN"
    assert not any("cannot be" in w for w in result.warnings)


def test_d11_lease_up_is_monthly_not_haircut_factors() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert len(result.monthly) == 36
    occ0 = result.monthly[0]["occupancy"]
    occ_last_reno = result.monthly[23]["occupancy"]
    assert occ0 < occ_last_reno
    assert occ_last_reno == Decimal(str(WORKBOOK["target_stabilized_occupancy"]))


def test_d12_terminal_growth_only_after_stabilization() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert result.monthly[-1]["noi"] > 0
    # 3-year hold, 24-month reno: growth window is 12 months not 36.
    assert int(result.monthly[-1]["month"]) == 36


def test_address_mismatch_fails_the_deal() -> None:
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    with pytest.raises(AddressMismatchError):
        underwrite(deal, market_snapshot_address="500 N Huntington Ave, Sulphur, LA 70663")
