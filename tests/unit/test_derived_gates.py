"""Derived hard gates: NO requires fresh evidence; UNKNOWN blocks."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.gates import GATE_SPECS, derive_gate, evidence_present_and_fresh
from deal_engine.underwrite.model import InsuranceQuote, QuoteStatus
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.provenance import verified


def test_uninsurable_absent_quote_is_unknown_and_blocks() -> None:
    result = underwrite(peppermill_deal(justified_opex=True, loan_type="BANK"))
    ins = next(g for g in result.gates if g["gate"] == "uninsurable")
    assert ins["answer"] == "UNKNOWN"
    assert ins["blocked"] is True
    assert not any("cannot be" in w for w in result.warnings)


def test_uninsurable_no_with_fresh_quoted_evidence() -> None:
    today = date(2026, 8, 15)
    base = peppermill_deal(justified_opex=True, loan_type="BANK")
    deal = base.model_copy(
        update={
            "insurance_quote": InsuranceQuote(
                carrier="Test Mutual",
                premium=Decimal("65000"),
                quote_status=QuoteStatus.QUOTED,
                effective_date=today - timedelta(days=10),
            ),
            "opex_line_items": [
                line.model_copy(update={"quote_status": QuoteStatus.QUOTED})
                if line.code == "insurance"
                else line
                for line in base.opex_line_items
            ],
        }
    )
    gate = derive_gate(deal, "uninsurable", "No", today=today)
    assert gate == {"gate": "uninsurable", "answer": "NO", "blocked": False}


def test_stale_quote_forces_unknown() -> None:
    today = date(2026, 8, 15)
    deal = peppermill_deal(justified_opex=True, loan_type="BANK").model_copy(
        update={
            "insurance_quote": InsuranceQuote(
                carrier="Test Mutual",
                premium=Decimal("65000"),
                quote_status=QuoteStatus.QUOTED,
                effective_date=today - timedelta(days=400),
            )
        }
    )
    gate = derive_gate(deal, "uninsurable", "No", today=today)
    assert gate["answer"] == "UNKNOWN"
    assert gate["blocked"] is True


@pytest.mark.parametrize("gate_key", list(GATE_SPECS))
def test_property_no_implies_fresh_evidence(gate_key: str) -> None:
    today = date(2026, 8, 15)
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    if gate_key == "uninsurable":
        deal = deal.model_copy(
            update={
                "insurance_quote": InsuranceQuote(
                    carrier="Mutual",
                    premium=Decimal("1"),
                    quote_status=QuoteStatus.QUOTED,
                    effective_date=today,
                )
            }
        )
    else:
        answers = dict(deal.hard_gate_answers)
        answers[gate_key] = verified("No", source="phase I", as_of=today, entered_by="test")
        deal = deal.model_copy(update={"hard_gate_answers": answers})
    gate = derive_gate(deal, gate_key, "No", today=today)
    assert gate["answer"] == "NO"
    assert evidence_present_and_fresh(deal, GATE_SPECS[gate_key], today=today)


@pytest.mark.parametrize("gate_key", list(GATE_SPECS))
def test_property_answer_no_never_without_evidence(gate_key: str) -> None:
    today = date(2026, 8, 15)
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    gate = derive_gate(deal, gate_key, "No", today=today)
    if gate["answer"] == "NO":
        assert evidence_present_and_fresh(deal, GATE_SPECS[gate_key], today=today)
    else:
        assert gate["answer"] == "UNKNOWN"
        assert gate["blocked"] is True
