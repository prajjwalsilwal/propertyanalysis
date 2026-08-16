"""The market layer must be bound to the deal's subject address."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from deal_engine.errors import AddressMismatchError
from deal_engine.geo.address import require_same_address
from deal_engine.markets import load_market
from deal_engine.types import Observation

BEGLIS = "2877 S Beglis Pkwy, Sulphur, LA 70665"
HUNTINGTON = "500 N Huntington Ave, Sulphur, LA 70663"


def test_sulphur_market_seed_is_beglis_not_huntington() -> None:
    sulphur = load_market("sulphur_la")
    assert sulphur.seed_address == BEGLIS
    assert "Huntington" not in sulphur.seed_address


def test_ring_observation_requires_subject_address() -> None:
    with pytest.raises(ValueError, match="subject_address"):
        Observation(
            geo_type="ring",
            geo_code="1mi",
            metric_code="acs_median_gross_rent",
            period_start=date(2019, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("900"),
            vintage="acs5_2023",
            retrieval_url="https://www2.census.gov/programs-surveys/acs/summary_file/2023/x",
        )


def test_ring_observation_accepts_subject_address() -> None:
    obs = Observation(
        geo_type="ring",
        geo_code="1mi",
        metric_code="acs_median_gross_rent",
        period_start=date(2019, 1, 1),
        period_end=date(2023, 12, 31),
        value=Decimal("900"),
        vintage="acs5_2023",
        retrieval_url="https://www2.census.gov/programs-surveys/acs/summary_file/2023/x",
        subject_address=BEGLIS,
    )
    assert obs.subject_address == BEGLIS


def test_deal_fails_when_snapshot_address_differs() -> None:
    with pytest.raises(AddressMismatchError, match="does not match"):
        require_same_address(BEGLIS, HUNTINGTON)


def test_deal_accepts_matching_snapshot_address() -> None:
    require_same_address(BEGLIS, "2877 s beglis pkwy,  sulphur, la 70665")
