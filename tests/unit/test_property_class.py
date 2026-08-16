"""property_class is broker opinion: SUBJECTIVE, never VERIFIED, never in calculations."""

from __future__ import annotations

from datetime import date

import pytest
from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.provenance import InputStatus, subjective, verified


def test_property_class_cannot_be_verified() -> None:
    from deal_engine.underwrite.model import Deal

    payload = peppermill_deal().model_dump()
    payload["property_class"] = verified("A", source="broker OM", as_of=date(2026, 1, 1))
    with pytest.raises(ValueError, match="SUBJECTIVE"):
        Deal.model_validate(payload)


def test_property_class_on_peppermill_is_subjective() -> None:
    deal = peppermill_deal()
    assert deal.property_class.status is InputStatus.SUBJECTIVE


def test_property_class_does_not_change_underwrite_outputs() -> None:
    a = peppermill_deal(justified_opex=True, loan_type="BANK")
    b = a.model_copy(update={"property_class": subjective("A+")})
    ra = underwrite(a)
    rb = underwrite(b)
    assert ra.noi_stabilized == rb.noi_stabilized
    assert ra.entry_cap == rb.entry_cap
    assert ra.scorecard == rb.scorecard
    assert ra.dscr_min == rb.dscr_min


def test_property_class_is_absent_from_engine_source() -> None:
    from pathlib import Path

    text = Path("src/deal_engine/underwrite/engine.py").read_text(encoding="utf-8")
    assert "property_class" not in text

