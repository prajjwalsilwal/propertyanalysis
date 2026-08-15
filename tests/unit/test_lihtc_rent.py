from __future__ import annotations

from decimal import Decimal

from deal_engine.features.lihtc_rent import (
    imputed_persons,
    interpolate_income_limit,
    max_gross_rent,
    size_adjustment,
)


def test_imputed_household_size_is_1p_studio_else_1_5_times_bedrooms() -> None:
    assert imputed_persons(0) == Decimal("1")
    assert imputed_persons(1) == Decimal("1.5")
    assert imputed_persons(2) == Decimal("3")
    assert imputed_persons(3) == Decimal("4.5")
    assert imputed_persons(4) == Decimal("6")


def test_size_adjustment_uses_hud_percents_and_interpolates_half_steps() -> None:
    assert size_adjustment(Decimal("1")) == Decimal("0.70")
    assert size_adjustment(Decimal("1.5")) == Decimal("0.75")
    assert size_adjustment(Decimal("2")) == Decimal("0.80")
    assert size_adjustment(Decimal("3")) == Decimal("0.90")
    assert size_adjustment(Decimal("4")) == Decimal("1.00")
    assert size_adjustment(Decimal("4.5")) == Decimal("1.04")
    assert size_adjustment(Decimal("5")) == Decimal("1.08")


def test_calcasieu_published_2br_60_agrees_with_section42_formula() -> None:
    """Lake Charles HMFA FY2026 MTSP-IncAvg Lim60_26p4=55800, Lim60_26p3=50220.

    2BR imputed size is 3 persons. Formula: 0.90 x 4-person 60% AMI.
    Published 3-person 60% equals that product. Max gross rent = 0.30 x IL / 12.
    """
    published_4p_60 = Decimal("55800")
    published_3p_60 = Decimal("50220")
    assert published_4p_60 * size_adjustment(Decimal("3")) == published_3p_60
    by_persons = {3: published_3p_60, 4: published_4p_60}
    assert interpolate_income_limit(by_persons, Decimal("3")) == published_3p_60
    assert max_gross_rent(published_3p_60) == Decimal("1255.5")
