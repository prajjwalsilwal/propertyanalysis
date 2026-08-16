"""BEA and HUD USPS fetch when keys exist; otherwise BLOCKED_EXTERNAL."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
import respx

from deal_engine.adapters.pending import BeaRegionalAdapter, HudUspsVacancyAdapter
from deal_engine.errors import AdapterBlockedError, CredentialRequiredError
from deal_engine.types import GeoKeySet


@pytest.mark.asyncio
async def test_bea_missing_key_is_blocked(sulphur_geo: GeoKeySet) -> None:
    async with httpx.AsyncClient() as client:
        adapter = BeaRegionalAdapter(client, api_key="")
        with pytest.raises(CredentialRequiredError):
            _ = [obs async for obs in adapter.fetch(sulphur_geo, None)]


@pytest.mark.asyncio
async def test_bea_mocked_200_writes_personal_income(sulphur_geo: GeoKeySet) -> None:
    payload = {
        "BEAAPI": {
            "Results": {
                "Data": [
                    {"GeoFips": "22019", "TimePeriod": "2022", "DataValue": "9,000,000"},
                    {"GeoFips": "22019", "TimePeriod": "2023", "DataValue": "10,500,000"},
                ]
            }
        }
    }
    with respx.mock:
        respx.get(url__regex=r"https://apps\.bea\.gov/api/data.*").mock(return_value=httpx.Response(200, json=payload))
        async with httpx.AsyncClient() as client:
            adapter = BeaRegionalAdapter(client, api_key="test-key")
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    assert len(rows) == 1
    assert rows[0].metric_code == "bea_personal_income"
    assert rows[0].value == Decimal("10500000")
    assert "UserID=REDACTED" in rows[0].retrieval_url


@pytest.mark.asyncio
async def test_usps_missing_key_is_blocked(sulphur_geo: GeoKeySet) -> None:
    async with httpx.AsyncClient() as client:
        adapter = HudUspsVacancyAdapter(client, token="")
        with pytest.raises(CredentialRequiredError):
            _ = [obs async for obs in adapter.fetch(sulphur_geo, None)]


@pytest.mark.asyncio
async def test_usps_mocked_200_writes_vacancy(sulphur_geo: GeoKeySet) -> None:
    payload = {"data": {"totalVacancyRate": "0.082"}}
    with respx.mock:
        respx.get(url__regex=r"https://www\.huduser\.gov/hudapi/public/usps.*").mock(
            return_value=httpx.Response(200, json=payload)
        )
        async with httpx.AsyncClient() as client:
            adapter = HudUspsVacancyAdapter(client, token="test-token")
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    assert len(rows) == 1
    assert rows[0].value == Decimal("0.082")
    assert rows[0].metric_code == "vacancy_usps_raw"


@pytest.mark.asyncio
async def test_usps_404_is_blocked_not_acs_fill(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://www\.huduser\.gov/hudapi/public/usps.*").mock(
            return_value=httpx.Response(404, text="not found")
        )
        async with httpx.AsyncClient() as client:
            adapter = HudUspsVacancyAdapter(client, token="test-token")
            with pytest.raises(AdapterBlockedError) as exc:
                _ = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    assert "not filled from ACS" in str(exc.value)
