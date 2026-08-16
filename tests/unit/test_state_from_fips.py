"""State from FIPS; TX/OH subjects must not silently carry LA or DC geoids."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from deal_engine.adapters.ladotd_aadt import LadotdAadtAdapter
from deal_engine.analysis.runner import _bag_from_report
from deal_engine.constants import API_SMOKE_COUNTY_FIPS, HUD_API_SMOKE_ENTITY
from deal_engine.errors import AdapterBlockedError
from deal_engine.geo.state_fips import state_abbr_from_fips
from deal_engine.types import GeoKeySet, Observation


def test_state_abbr_from_fips() -> None:
    assert state_abbr_from_fips("22") == "LA"
    assert state_abbr_from_fips("48") == "TX"
    assert state_abbr_from_fips("39") == "OH"
    assert state_abbr_from_fips("11") == "DC"
    assert state_abbr_from_fips(None) == "XX"
    assert state_abbr_from_fips("99") == "XX"


def test_bag_from_report_derives_tx_and_oh_state() -> None:
    tx_report = {
        "geo": {"state": "48", "county": "48201", "tract": "48201210500"},
        "observations": [
            {
                "metric_code": "acs_median_gross_rent",
                "geo_type": "county",
                "geo_code": "48201",
                "value": "1200",
            }
        ],
    }
    oh_report = {
        "geo": {"state": "39", "county": "39049", "tract": "39049000100"},
        "observations": [
            {
                "metric_code": "acs_median_gross_rent",
                "geo_type": "county",
                "geo_code": "39049",
                "value": "1100",
            }
        ],
    }
    tx_bag = _bag_from_report(tx_report, "100 Congress Ave, Austin, TX 78701")
    oh_bag = _bag_from_report(oh_report, "1 Capitol Sq, Columbus, OH 43215")
    assert tx_bag.state == "TX"
    assert oh_bag.state == "OH"
    assert tx_bag.county.startswith("48")
    assert oh_bag.county.startswith("39")
    assert not tx_bag.county.startswith("22")
    assert "11001" not in tx_bag.county


def _geo(state: str, county: str, address: str) -> GeoKeySet:
    return GeoKeySet(
        address=address,
        matched_address=address,
        lat=30.0,
        lon=-97.0,
        state=state,
        county=county,
        tract=f"{county}0100",
        names={},
        retrieval_url="https://example.test/geo",
        retrieved_at_iso="2026-08-15T00:00:00+00:00",
    )


@pytest.mark.asyncio
async def test_ladotd_outside_louisiana_is_blocked_external() -> None:
    tx = _geo("48", "48201", "100 Congress Ave, Austin, TX 78701")
    async with httpx.AsyncClient() as client:
        adapter = LadotdAadtAdapter(client)
        with pytest.raises(AdapterBlockedError, match="Louisiana-only"):
            _ = [obs async for obs in adapter.fetch(tx, None)]


def test_tx_oh_observations_reject_la_and_dc_geoids() -> None:
    """Subject rows for TX/OH must not use LA 22 or DC 11001 geoids (smoke URLs excepted)."""
    forbidden_prefixes = ("22",)
    forbidden_codes = {API_SMOKE_COUNTY_FIPS, "11001", HUD_API_SMOKE_ENTITY}

    def _assert_clean(obs: Observation, *, state: str) -> None:
        if obs.geo_type in {"nation", "region"}:
            return
        code = str(obs.geo_code)
        assert not any(code.startswith(p) for p in forbidden_prefixes), code
        assert code not in forbidden_codes, code
        assert state_abbr_from_fips(state) in {"TX", "OH"}

    tx_obs = Observation(
        geo_type="county",
        geo_code="48201",
        metric_code="acs_median_gross_rent",
        period_start=__import__("datetime").date(2023, 1, 1),
        period_end=__import__("datetime").date(2023, 12, 31),
        value=Decimal("1200"),
        vintage="acs5_2023",
        retrieval_url="https://example.test",
    )
    oh_obs = Observation(
        geo_type="county",
        geo_code="39049",
        metric_code="acs_median_gross_rent",
        period_start=__import__("datetime").date(2023, 1, 1),
        period_end=__import__("datetime").date(2023, 12, 31),
        value=Decimal("1100"),
        vintage="acs5_2023",
        retrieval_url="https://example.test",
    )
    _assert_clean(tx_obs, state="48")
    _assert_clean(oh_obs, state="39")

    bad = tx_obs.model_copy(update={"geo_code": "22019"})
    with pytest.raises(AssertionError):
        _assert_clean(bad, state="48")
