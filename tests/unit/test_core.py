from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from deal_engine.errors import GeoResolutionError
from deal_engine.geo.resolver import resolve_address
from deal_engine.http_client import request_with_retry
from deal_engine.markets import list_markets, load_market
from deal_engine.types import Observation


@pytest.mark.asyncio
async def test_observation_rejects_relative_retrieval_url() -> None:
    with pytest.raises(ValueError, match="absolute"):
        Observation(
            geo_type="county",
            geo_code="22019",
            metric_code="pop",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("1"),
            vintage="v1",
            retrieval_url="/not/absolute",
        )


@pytest.mark.asyncio
async def test_load_sulphur_and_monroe_from_yaml() -> None:
    sulphur = load_market("sulphur_la")
    monroe = load_market("monroe_la")
    assert sulphur.county_fips == "22019"
    assert sulphur.cbsa == "29340"
    assert monroe.county_fips == "22073"
    assert monroe.cbsa == "33740"
    assert "sulphur_la" in list_markets()
    assert "monroe_la" in list_markets()


@pytest.mark.asyncio
async def test_geo_resolver_merges_default_and_extra_layers(geocoder_mock: respx.MockRouter) -> None:
    _ = geocoder_mock
    async with httpx.AsyncClient() as client:
        geo = await resolve_address(client, "2877 S Beglis Pkwy, Sulphur, LA 70663")
    assert geo.county == "22019"
    assert geo.place == "2212840"
    assert geo.cbsa == "29340"
    assert geo.zcta == "70665"
    assert geo.school_district == "2200330"
    assert geo.tract == "22019003300"
    assert geo.lat == pytest.approx(30.20972774378)
    assert geo.retrieval_url.startswith("https://geocoding.geo.census.gov/")


@pytest.mark.asyncio
async def test_geo_resolver_raises_on_empty_matches() -> None:
    with respx.mock:
        respx.get("https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress").mock(
            return_value=httpx.Response(200, json={"result": {"addressMatches": []}})
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(GeoResolutionError, match="no matches"):
                await resolve_address(client, "nowhere")


@pytest.mark.asyncio
async def test_retry_honors_retry_after_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    with respx.mock:
        respx.get("https://example.test/retry").mock(side_effect=handler)
        async with httpx.AsyncClient() as client:
            response = await request_with_retry(client, "GET", "https://example.test/retry")
    assert response.status_code == 200
    assert calls["n"] == 3


def test_credentials_present_reads_dotenv(tmp_path: Path) -> None:
    from deal_engine.settings import credentials_present

    empty = tmp_path / ".env"
    empty.write_text("CENSUS_API_KEY=\n", encoding="utf-8")
    assert credentials_present(empty) is False
    filled = tmp_path / "filled.env"
    filled.write_text("CENSUS_API_KEY=abc\n", encoding="utf-8")
    assert credentials_present(filled) is True


def test_missing_production_credentials_and_run_status() -> None:
    from deal_engine.ingest import overall_run_status
    from deal_engine.settings import Settings, missing_production_credentials

    empty = Settings(CENSUS_API_KEY="", HUD_USER_TOKEN="", BEA_API_KEY="", BLS_API_KEY="x")
    missing = missing_production_credentials(empty)
    assert missing == ["CENSUS_API_KEY", "HUD_USER_TOKEN", "BEA_API_KEY"]
    assert overall_run_status(missing_credentials=missing, adapter_statuses=["SUCCESS"]) == "DEGRADED"
    assert overall_run_status(missing_credentials=missing, adapter_statuses=["FAILED"]) == "FAILED"
    filled = Settings(CENSUS_API_KEY="a", HUD_USER_TOKEN="b", BEA_API_KEY="c")
    assert missing_production_credentials(filled) == []
    assert overall_run_status(missing_credentials=[], adapter_statuses=["SUCCESS", "BLOCKED_EXTERNAL"]) == "SUCCESS"
