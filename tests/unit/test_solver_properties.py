"""Max supportable price falls as OpEx or exit cap rises."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.model import OpexLine
from deal_engine.underwrite.provenance import verified
from deal_engine.underwrite.solver import max_supportable_price

_AS_OF = date(2026, 8, 1)
_SRC = "T-12"


def _verified_deal(opex_scale: Decimal = Decimal("1"), exit_cap: Decimal | None = None):
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    lines = []
    for line in deal.opex_line_items:
        cur = Decimal(str(line.current.value)) * opex_scale
        stab = Decimal(str(line.stabilized.value)) * opex_scale
        lines.append(
            OpexLine(
                code=line.code,
                name=line.name,
                current=verified(cur, source=_SRC, as_of=_AS_OF, entered_by="t"),
                stabilized=verified(stab, source=_SRC, as_of=_AS_OF, entered_by="t"),
                reduction_justification=line.reduction_justification,
                quote_status="QUOTED" if line.code == "insurance" else line.quote_status,
                named_storm_deductible_pct=line.named_storm_deductible_pct,
            )
        )
    cap = deal.exit_cap if exit_cap is None else verified(exit_cap, source=_SRC, as_of=_AS_OF, entered_by="t")
    return deal.model_copy(
        update={
            "purchase_price": verified(
                deal.purchase_price.value, source="PSA executed 2026-08-01", as_of=_AS_OF, entered_by="t"
            ),
            "current_egi": verified(deal.current_egi.value, source=_SRC, as_of=_AS_OF, entered_by="t"),
            "current_occupancy": verified(
                deal.current_occupancy.value, source=_SRC, as_of=_AS_OF, entered_by="t"
            ),
            "opex_line_items": lines,
            "loan_amount": deal.loan_amount.model_copy(update={"value": Decimal("3000000")}),
            "exit_cap": cap,
            "cap_compression_justification": "test",
        }
    )


def test_max_supportable_price_falls_as_opex_rises() -> None:
    low, _ = max_supportable_price(_verified_deal(Decimal("1.0")))
    high, _ = max_supportable_price(_verified_deal(Decimal("1.2")))
    assert low is not None and high is not None
    assert high <= low


def test_max_supportable_price_falls_as_exit_cap_rises() -> None:
    tight, _ = max_supportable_price(_verified_deal(exit_cap=Decimal("0.07")))
    wide, _ = max_supportable_price(_verified_deal(exit_cap=Decimal("0.10")))
    assert tight is not None and wide is not None
    assert wide <= tight
