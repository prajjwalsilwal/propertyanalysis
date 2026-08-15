"""Section 42 LIHTC max-rent helpers. Published MTSP person limits are the source of truth."""

from __future__ import annotations

from decimal import Decimal

# HUD family-size adjustments applied to the 4-person limit (Section 42 / HUD IL).
# Half-person steps interpolate the adjacent integers.
SIZE_ADJUSTMENT_AT_PERSONS: dict[int, Decimal] = {
    1: Decimal("0.70"),
    2: Decimal("0.80"),
    3: Decimal("0.90"),
    4: Decimal("1.00"),
    5: Decimal("1.08"),
}

RENT_SHARE_OF_INCOME = Decimal("0.30")
MONTHS_PER_YEAR = 12


def imputed_persons(bedrooms: int) -> Decimal:
    """1.5 persons per bedroom; a studio (0BR) is one person."""
    if bedrooms == 0:
        return Decimal("1")
    return Decimal("15") / Decimal("10") * Decimal(bedrooms)


def size_adjustment(persons: Decimal) -> Decimal:
    """Share of the 4-person income limit for an imputed household size."""
    lo = int(persons)
    if persons == Decimal(lo):
        return SIZE_ADJUSTMENT_AT_PERSONS[lo]
    hi = lo + 1
    frac = persons - Decimal(lo)
    return SIZE_ADJUSTMENT_AT_PERSONS[lo] + (
        SIZE_ADJUSTMENT_AT_PERSONS[hi] - SIZE_ADJUSTMENT_AT_PERSONS[lo]
    ) * frac


def interpolate_income_limit(
    by_persons: dict[int, Decimal],
    size: Decimal,
) -> Decimal | None:
    """Look up a published 1-8 person limit, interpolating half-person sizes."""
    lo = int(size)
    if persons_is_integer(size):
        return by_persons.get(lo)
    hi = lo + 1
    left = by_persons.get(lo)
    right = by_persons.get(hi)
    if left is None or right is None:
        return None
    frac = size - Decimal(lo)
    return left + (right - left) * frac


def persons_is_integer(size: Decimal) -> bool:
    return size == Decimal(int(size))


def max_gross_rent(income_limit: Decimal) -> Decimal:
    """Section 42: 30% of the applicable income limit, monthly."""
    return income_limit * RENT_SHARE_OF_INCOME / Decimal(MONTHS_PER_YEAR)
