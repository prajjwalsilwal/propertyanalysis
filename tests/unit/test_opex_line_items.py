"""OpEx reduction messages are per line item with distinct dollars."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.model import Deal, OpexLine, QuoteStatus
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.provenance import assumed


def _deal_with_lines(lines: list[OpexLine]) -> Deal:
    deal = peppermill_deal(justified_opex=True, fresh=True)
    return deal.model_copy(
        update={
            "opex_line_items": lines,
            "cap_compression_justification": assumed("test"),
        }
    )


def test_opex_failures_use_distinct_line_item_dollars() -> None:
    lines = [
        OpexLine(
            code="taxes",
            name="Taxes",
            current=assumed(Decimal("60000")),
            stabilized=assumed(Decimal("48000")),
            reduction_justification=None,
            quote_status=QuoteStatus.ESTIMATED,
        ),
        OpexLine(
            code="insurance",
            name="Insurance",
            current=assumed(Decimal("72000")),
            stabilized=assumed(Decimal("55000")),
            reduction_justification=None,
            quote_status=QuoteStatus.ABSENT,
            named_storm_deductible_pct=Decimal("0.02"),
        ),
        OpexLine(
            code="payroll",
            name="Payroll",
            current=assumed(Decimal("90000")),
            stabilized=assumed(Decimal("81000")),
            reduction_justification=None,
            quote_status=QuoteStatus.ESTIMATED,
        ),
    ]
    result = underwrite(_deal_with_lines(lines), solve_max_price=False)
    tax_msgs = [f for f in result.failures if f.startswith("taxes:")]
    ins_msgs = [f for f in result.failures if f.startswith("insurance:")]
    pay_msgs = [f for f in result.failures if f.startswith("payroll:")]
    assert len(tax_msgs) == 1
    assert len(ins_msgs) == 1
    assert len(pay_msgs) == 1
    assert "$48,000" in tax_msgs[0] and "$60,000" in tax_msgs[0]
    assert "$55,000" in ins_msgs[0] and "$72,000" in ins_msgs[0]
    assert "$81,000" in pay_msgs[0] and "$90,000" in pay_msgs[0]
    assert tax_msgs[0] != ins_msgs[0] != pay_msgs[0]
    assert "reassessment" in tax_msgs[0].lower()
    assert "Trims below current require a justification note" in ins_msgs[0]


def test_louisiana_taxes_below_current_is_hard_failure() -> None:
    lines = [
        OpexLine(
            code="taxes",
            name="Taxes",
            current=assumed(Decimal("60000")),
            stabilized=assumed(Decimal("48000")),
            reduction_justification=None,
            quote_status=QuoteStatus.ESTIMATED,
        ),
        OpexLine(
            code="insurance",
            name="Insurance",
            current=assumed(Decimal("50000")),
            stabilized=assumed(Decimal("50000")),
            reduction_justification=None,
            quote_status=QuoteStatus.ESTIMATED,
        ),
    ]
    deal = _deal_with_lines(lines)
    assert "LA" in str(deal.address.value)
    result = underwrite(deal, solve_max_price=False)
    tax = next(f for f in result.failures if f.startswith("taxes:"))
    assert "hard failure" in tax.lower() or "reassessment" in tax.lower()
