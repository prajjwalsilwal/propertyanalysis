"""Computed 1-mile rings are not parish copies; thin population → null."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.adapters.census_acs import _aggregate_ring
from deal_engine.constants import RING_MIN_POPULATION


def _member(
    *,
    rent: Decimal,
    pop: Decimal,
    area: Decimal,
    county_rent: Decimal | None = None,
) -> dict[str, object]:
    _ = county_rent
    return {
        "geoid": "x",
        "area": area,
        "values": {
            "acs_median_gross_rent": (rent, Decimal("20")),
            "acs_total_pop": (pop, Decimal("10")),
        },
    }


def test_one_mile_ring_is_not_county_copy_when_tracts_differ() -> None:
    county_rent = Decimal("1096")
    # Two equal-area tracts inside the ring with rents far from the county median.
    members = [
        _member(rent=Decimal("800"), pop=Decimal("2000"), area=Decimal("1"), county_rent=county_rent),
        _member(rent=Decimal("900"), pop=Decimal("2000"), area=Decimal("1"), county_rent=county_rent),
    ]
    value, moe = _aggregate_ring(members, "acs_median_gross_rent")
    assert value is not None
    assert value == Decimal("850")
    assert value != county_rent
    assert moe is not None


def test_insufficient_ring_population_yields_null_not_parent_fill() -> None:
    members = [
        _member(
            rent=Decimal("800"),
            pop=Decimal(RING_MIN_POPULATION) / Decimal("4"),
            area=Decimal("1"),
        ),
        _member(
            rent=Decimal("900"),
            pop=Decimal(RING_MIN_POPULATION) / Decimal("4"),
            area=Decimal("1"),
        ),
    ]
    assert _ring_pop(members) < RING_MIN_POPULATION
    value, moe = _aggregate_ring(members, "acs_median_gross_rent")
    assert value is None
    assert moe is None


def _ring_pop(members: list[dict[str, object]]) -> Decimal:
    from deal_engine.adapters.census_acs import _ring_population

    return _ring_population(members)
