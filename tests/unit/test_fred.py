"""FRED adapter: rates and regional CPI; missing key is BLOCKED_CONFIG."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
import respx

from deal_engine.adapters.fred import FredAdapter
from deal_engine.errors import AdapterBlockedError
from deal_engine.underwrite.market_defaults import apply_market_defaults
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.provenance import InputStatus


@pytest.mark.asyncio
async def test_fred_missing_key_is_blocked_config() -> None:
    async with httpx.AsyncClient() as client:
        adapter = FredAdapter(client, "")
        smoke = await adapter.smoke_test()
    assert smoke.status == "BLOCKED_CONFIG"


@pytest.mark.asyncio
@respx.mock
async def test_fred_404_is_blocked_external(sulphur_geo) -> None:
    respx.get(url__regex=r".*fred/series/observations.*").mock(
        return_value=httpx.Response(404, text="not found")
    )
    async with httpx.AsyncClient() as client:
        adapter = FredAdapter(client, "test-key")
        with pytest.raises(AdapterBlockedError, match="404"):
            _ = [obs async for obs in adapter.fetch(sulphur_geo, None)]


@pytest.mark.asyncio
@respx.mock
async def test_fred_fetch_writes_rate_observations(sulphur_geo) -> None:
    payload = {
        "observations": [
            {"date": "2026-08-01", "value": "."},
            {"date": "2026-07-31", "value": "5.25"},
        ]
    }
    respx.get(url__regex=r".*series_id=SOFR.*").mock(return_value=httpx.Response(200, json=payload))
    respx.get(url__regex=r".*series_id=DGS10.*").mock(
        return_value=httpx.Response(200, json={"observations": [{"date": "2026-07-31", "value": "4.10"}]})
    )
    respx.get(url__regex=r".*series_id=OBMMIC30YF.*").mock(
        return_value=httpx.Response(200, json={"observations": [{"date": "2026-07-31", "value": "6.40"}]})
    )
    respx.get(url__regex=r".*series_id=CUUR0300SA0.*").mock(
        return_value=httpx.Response(200, json={"observations": [{"date": "2026-07-01", "value": "312.5"}]})
    )
    async with httpx.AsyncClient() as client:
        adapter = FredAdapter(client, "test-key")
        rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    codes = {r.metric_code for r in rows}
    assert "fred_sofr" in codes
    assert "fred_dgs10" in codes
    assert "fred_freddie_mf_rate" in codes
    assert "fred_cpi_south" in codes
    sofr = next(r for r in rows if r.metric_code == "fred_sofr")
    assert sofr.value == Decimal("0.0525")
    cpi = next(r for r in rows if r.metric_code == "fred_cpi_south")
    assert cpi.value == Decimal("312.5")
    assert cpi.geo_type == "region"


def test_market_defaults_overlay_freddie_rate_on_assumed_debt() -> None:
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    assert deal.interest_rate.status is InputStatus.ASSUMED
    updated, _ = apply_market_defaults(
        deal,
        {
            "fred_freddie_mf_rate": Decimal("0.064"),
            "fred_dgs10": Decimal("0.041"),
            "fred_sofr": Decimal("0.052"),
        },
    )
    assert updated.interest_rate.status is InputStatus.ESTIMATED
    assert updated.interest_rate.source == "FRED:OBMMIC30YF"
    assert updated.interest_rate.value == Decimal("0.064")
    factors = {r["factor"] for r in updated.scorecard}
    assert "dscr_min_policy" in factors
    assert "agency_debt_rate" in factors


def test_exit_cap_red_cites_fred_debt_series() -> None:
    from deal_engine.underwrite.engine import underwrite
    from deal_engine.underwrite.provenance import estimated
    from datetime import date

    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    deal = deal.model_copy(
        update={
            "interest_rate": estimated(
                Decimal("0.064"),
                source="FRED:OBMMIC30YF",
                as_of=date(2026, 8, 1),
                entered_by="fred",
            )
        }
    )
    result = underwrite(deal, solve_max_price=False)
    assert any("EXIT_CAP_RED" in w and "FRED:OBMMIC30YF" in w for w in result.warnings)
