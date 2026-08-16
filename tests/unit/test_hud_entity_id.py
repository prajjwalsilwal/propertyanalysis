"""HUD USER entity-id formatting and FMR outbound URL."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
import respx
from tests.conftest import _fmr_xlsx

from deal_engine.adapters.hud import HudFmrAdapter, hud_entity_id
from deal_engine.constants import HUD_API_SMOKE_ENTITY
from deal_engine.readout.features import FeatureBag
from deal_engine.types import GeoKeySet


def test_hud_entity_id_louisiana_county() -> None:
    assert hud_entity_id("22", "019") == "2201999999"
    assert hud_entity_id("22", "22019") == "2201999999"


def test_hud_entity_id_texas_county() -> None:
    assert hud_entity_id("48", "201") == "4820199999"
    assert hud_entity_id("48", "48201") == "4820199999"


def test_hud_entity_id_metro_hmfa_pad() -> None:
    # Documented HUD metro / HMFA entity form for Lake Charles HMFA (CBSA 29340).
    assert hud_entity_id("22", "29340", kind="metro") == "METRO29340M29340"


def test_hud_api_smoke_entity_is_documented_dc() -> None:
    assert HUD_API_SMOKE_ENTITY == "1100199999"


@pytest.mark.asyncio
async def test_sulphur_fmr_api_url_is_ten_digit_entity(sulphur_geo: GeoKeySet) -> None:
    seen: list[str] = []

    def capture(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(400, text="bad entity")

    with respx.mock:
        respx.get(url__regex=r"https://www\.huduser\.gov/hudapi/public/fmr/data/.*").mock(
            side_effect=capture
        )
        respx.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/fmr/.*\.xlsx").mock(
            return_value=httpx.Response(200, content=_fmr_xlsx())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudFmrAdapter(client, token="tok").fetch(sulphur_geo, None)]
    assert any(url.endswith("/fmr/data/2201999999") for url in seen)
    assert not any("/fmr/data/22019" == url.rsplit("/", 1)[-1] or url.endswith("/fmr/data/22019") for url in seen)
    two_br = next(obs for obs in rows if obs.metric_code == "fmr_2br")
    assert two_br.value == Decimal("1217")


def test_feature_bag_aliases_fmr_2br_to_hud_fmr_2br() -> None:
    bag = FeatureBag(
        [
            {
                "metric_code": "fmr_2br",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "1217",
            }
        ],
        subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        tract="22019003300",
        county="22019",
    )
    assert bag.county_get("hud_fmr_2br") == Decimal("1217")
    assert bag.county_get("fmr_2br") == Decimal("1217")
