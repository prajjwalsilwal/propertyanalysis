"""Ring cells bind to subject_address. County/tract never fill a ring."""

from __future__ import annotations

from decimal import Decimal

import pytest
from tests.fixtures.peppermill import BEGLIS

from deal_engine.completeness import live_gate_failures
from deal_engine.errors import RingDataMissingError
from deal_engine.report import require_subject_rings, ring_value

HUNTINGTON = "500 N Huntington Ave, Sulphur, LA 70663"

_OK_COMPLETE = {
    "overall_fraction": 1.0,
    "layers": {"census": {"fraction": 1.0}, "labor": {"fraction": 1.0}},
}


def _obs(
    metric: str,
    geo_type: str,
    geo_code: str,
    value: str,
    *,
    subject_address: str | None = None,
) -> dict[str, str | None]:
    return {
        "metric_code": metric,
        "geo_type": geo_type,
        "geo_code": geo_code,
        "value": value,
        "subject_address": subject_address,
        "source_code": "census_acs",
        "retrieved_at": "2026-08-15T00:00:00+00:00",
        "retrieval_url": "https://www2.census.gov/programs-surveys/acs/summary_file/2023/x",
    }


def _subject_rings(address: str, rent: str = "935") -> list[dict[str, str | None]]:
    return [
        _obs("acs_median_gross_rent", "ring", "1mi", rent, subject_address=address),
        _obs("acs_median_gross_rent", "ring", "3mi", "1083", subject_address=address),
        _obs("acs_median_gross_rent", "ring", "5mi", "1113", subject_address=address),
        _obs("acs_median_gross_rent", "tract", "22019003300", "1225"),
        _obs("acs_median_gross_rent", "county", "22019", "1096"),
    ]


def test_live_gate_fails_when_deal_has_no_rings_for_its_address() -> None:
    observations = [
        _obs("acs_median_gross_rent", "county", "22019", "1096"),
        _obs("acs_median_gross_rent", "tract", "22019003300", "1225"),
        *_subject_rings(HUNTINGTON),
    ]
    failures = live_gate_failures(
        _OK_COMPLETE,
        [],
        observations=observations,
        subject_address=BEGLIS,
    )
    assert failures
    assert any("ring" in item.lower() and "subject" in item.lower() for item in failures)


def test_live_gate_passes_when_rings_match_subject_address() -> None:
    failures = live_gate_failures(
        _OK_COMPLETE,
        [],
        observations=_subject_rings(BEGLIS),
        subject_address=BEGLIS,
    )
    assert not any("ring" in item.lower() and "subject" in item.lower() for item in failures)


def test_require_subject_rings_fails_when_absent() -> None:
    with pytest.raises(RingDataMissingError, match="Beglis"):
        require_subject_rings(
            [_obs("acs_median_gross_rent", "county", "22019", "1096")],
            BEGLIS,
        )


def test_require_subject_rings_ignores_other_address_rings() -> None:
    with pytest.raises(RingDataMissingError):
        require_subject_rings(_subject_rings(HUNTINGTON), BEGLIS)


def test_ring_value_uses_only_matching_subject_address() -> None:
    rows = [
        *_subject_rings(HUNTINGTON, rent="800"),
        *_subject_rings(BEGLIS, rent="935"),
    ]
    assert ring_value(rows, "acs_median_gross_rent", "1mi", BEGLIS) == Decimal("935")


def test_missing_ring_is_not_filled_from_county_or_tract() -> None:
    rows = [
        _obs("acs_median_gross_rent", "county", "22019", "1096"),
        _obs("acs_median_gross_rent", "tract", "22019003300", "1225"),
    ]
    with pytest.raises(RingDataMissingError):
        ring_value(rows, "acs_median_gross_rent", "1mi", BEGLIS)


def test_no_ring_cell_equals_county_or_tract_unless_independently_stored() -> None:
    """Property: a missing ring never silently equals the county/tract figure."""
    for county, tract, ring in (("1096", "1225", "935"), ("800", "800", "800"), ("1", "2", "1")):
        rows = [
            _obs("acs_median_gross_rent", "county", "22019", county),
            _obs("acs_median_gross_rent", "tract", "22019003300", tract),
            _obs("acs_median_gross_rent", "ring", "1mi", ring, subject_address=BEGLIS),
            _obs("acs_median_gross_rent", "ring", "3mi", ring, subject_address=BEGLIS),
            _obs("acs_median_gross_rent", "ring", "5mi", ring, subject_address=BEGLIS),
        ]
        got = ring_value(rows, "acs_median_gross_rent", "1mi", BEGLIS)
        assert got == Decimal(ring)
        # Independently stored ring may numerically equal county; that is allowed.
        # A report without that ring row must not return the county value.
        without = [row for row in rows if row["geo_type"] != "ring"]
        with pytest.raises(RingDataMissingError):
            ring_value(without, "acs_median_gross_rent", "1mi", BEGLIS)
