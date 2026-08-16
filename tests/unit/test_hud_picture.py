"""HUD Picture of Subsidized Households adapter."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
import respx
from tests.conftest import _picture_zip

from deal_engine.adapters.hud_picture import HudPictureSubsidizedAdapter
from deal_engine.types import GeoKeySet


@pytest.mark.asyncio
async def test_hud_picture_emits_tract_and_county(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/pictures/files/.*").mock(
            return_value=httpx.Response(200, content=_picture_zip())
        )
        async with httpx.AsyncClient() as client:
            adapter = HudPictureSubsidizedAdapter(client)
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    tract_units = next(o for o in rows if o.metric_code == "subsidized_units" and o.geo_type == "tract")
    vouchers = next(o for o in rows if o.metric_code == "voucher_units" and o.geo_type == "tract")
    county = next(o for o in rows if o.metric_code == "subsidized_units" and o.geo_type == "county")
    assert tract_units.value == Decimal("140")
    assert vouchers.value == Decimal("95")
    assert county.value == Decimal("4100")
    assert tract_units.geo_code == "22019003300"
