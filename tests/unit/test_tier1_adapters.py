"""Tier 1 free-data adapters: HUD MF, CHAS, Zillow, OpenFEMA disasters, NOAA."""

from __future__ import annotations

import gzip
import io
import zipfile
from datetime import date
from decimal import Decimal

import httpx
import pytest
import respx
from tests.conftest import _xlsx_bytes

from deal_engine.adapters.fema_disasters import FemaDisastersAdapter
from deal_engine.adapters.hud_chas import HudChasAdapter
from deal_engine.adapters.hud_mf_section8 import HudMfSection8Adapter
from deal_engine.adapters.noaa_storm_events import NoaaStormEventsAdapter
from deal_engine.adapters.zillow_research import ZillowResearchAdapter
from deal_engine.errors import AdapterBlockedError
from deal_engine.types import GeoKeySet

INDEX_HTML = """
<a href="/sites/dfiles/Housing/documents/contractrenewaallcontracts.xls">contracts</a>
<a href="/sites/dfiles/Housing/documents/activeportfoliopropdata.xlsx">properties</a>
"""


def _chas_zip(geoid: str = "1400000US22019003300") -> bytes:
    csv_text = (
        "source,sumlevel,geoid,name,st,cnty,T8_est69,T8_est73,T8_est76\n"
        f"2018thru2022,140,{geoid},Tract,22,019,100,40,25\n"
        "2018thru2022,140,1400000US22073000100,Other,22,073,80,10,5\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("140/Table8.csv", csv_text)
    return buf.getvalue()


def _zillow_csv(zip_code: str = "70665") -> str:
    return (
        "RegionID,RegionName,StateName,2024-01-31,2024-02-29,2025-12-31\n"
        f"1,{zip_code},LA,100,110,120\n"
        "2,70601,LA,90,91,92\n"
    )


def _noaa_index() -> str:
    return (
        '<a href="StormEvents_details-ftp_v1.0_d2024_c20260728.csv.gz">2024</a>'
        '<a href="StormEvents_details-ftp_v1.0_d2025_c20260728.csv.gz">2025</a>'
    )


def _noaa_gzip() -> bytes:
    csv_text = (
        "STATE,CZ_FIPS,DAMAGE_PROPERTY\n"
        "LOUISIANA,19,5.00K\n"
        "LOUISIANA,019,1.00M\n"
        "TEXAS,201,9.00M\n"
    )
    return gzip.compress(csv_text.encode("utf-8"))


@pytest.mark.asyncio
async def test_hud_mf_3mi_units_and_expirations(sulphur_geo: GeoKeySet) -> None:
    prop = _xlsx_bytes(
        [
            "property_id",
            "state_code",
            "county_code",
            "address_line1_text",
            "city_name_text",
            "zip_code",
            "latitude",
            "longitude",
            "total_assisted_unit_count",
            "is_sec8_ind",
            "census_tract",
        ],
        [
            [
                "8001",
                "LA",
                "019",
                "100 Nearby St",
                "Sulphur",
                "70665",
                str(sulphur_geo.lat),
                str(sulphur_geo.lon),
                "40",
                "Y",
                "22019003300",
            ],
            [
                "8002",
                "LA",
                "019",
                "200 Far St",
                "Lake Charles",
                "70601",
                "30.0",
                "-93.0",
                "80",
                "Y",
                "22019000100",
            ],
            [
                "9999",
                "TX",
                "201",
                "1 Out Of State",
                "Houston",
                "77002",
                "29.76",
                "-95.36",
                "200",
                "Y",
                "48201550100",
            ],
        ],
    )
    contracts = _xlsx_bytes(
        ["property_id", "program_type_name", "assisted_units_count", "tracs_current_expiration_date"],
        [
            ["8001", "HAP", "40", f"{date.today().year + 2}-01-15"],
            ["8002", "HAP", "80", f"{date.today().year + 1}-06-01"],
        ],
    )
    with respx.mock:
        respx.get("https://www.hud.gov/hud-partners/multifamily-preservation").mock(
            return_value=httpx.Response(200, text=INDEX_HTML)
        )
        respx.get("https://www.hud.gov/sites/dfiles/Housing/documents/activeportfoliopropdata.xlsx").mock(
            return_value=httpx.Response(200, content=prop)
        )
        respx.get("https://www.hud.gov/sites/dfiles/Housing/documents/contractrenewaallcontracts.xls").mock(
            return_value=httpx.Response(200, content=contracts)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudMfSection8Adapter(client).fetch(sulphur_geo, None)]
    ring = [row for row in rows if row.geo_type == "ring"]
    tract = [row for row in rows if row.geo_type == "tract"]
    by_code = {row.metric_code: row for row in ring}
    assert by_code["subsidized_properties"].value == Decimal("1")
    assert by_code["subsidized_properties"].geo_code == "3mi"
    assert by_code["units_expiring_within_5yr"].value == Decimal("40")
    programs = [row for row in ring if row.metric_code == "subsidized_units_by_program"]
    assert programs[0].value_text == "HAP"
    assert programs[0].value == Decimal("40")
    tract_by = {row.metric_code: row for row in tract}
    assert tract_by["subsidized_properties"].value == Decimal("1")
    assert tract_by["subsidized_properties"].geo_code == "22019003300"


@pytest.mark.asyncio
async def test_hud_mf_missing_lat_is_skipped_not_zero(sulphur_geo: GeoKeySet) -> None:
    prop = _xlsx_bytes(
        ["property_id", "state_code", "county_code", "address_line1_text", "city_name_text", "zip_code"],
        [["8001", "LA", "019", "100 Nearby St", "Sulphur", "70665"]],
    )
    contracts = _xlsx_bytes(
        ["property_id", "program_type_name", "assisted_units_count", "tracs_current_expiration_date"],
        [["8001", "HAP", "40", f"{date.today().year + 2}-01-15"]],
    )
    with respx.mock:
        respx.get("https://www.hud.gov/hud-partners/multifamily-preservation").mock(
            return_value=httpx.Response(200, text=INDEX_HTML)
        )
        respx.get("https://www.hud.gov/sites/dfiles/Housing/documents/activeportfoliopropdata.xlsx").mock(
            return_value=httpx.Response(200, content=prop)
        )
        respx.get("https://www.hud.gov/sites/dfiles/Housing/documents/contractrenewaallcontracts.xls").mock(
            return_value=httpx.Response(200, content=contracts)
        )
        respx.get("https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress").mock(
            return_value=httpx.Response(200, json={"result": {"addressMatches": []}})
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError, match="not written as zero"):
                _ = [obs async for obs in HudMfSection8Adapter(client).fetch(sulphur_geo, None)]


@pytest.mark.asyncio
async def test_chas_tract_metrics(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.huduser.gov/portal/datasets/cp/2018thru2022-140-csv.zip").mock(
            return_value=httpx.Response(200, content=_chas_zip())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudChasAdapter(client).fetch(sulphur_geo, None)]
    by_code = {row.metric_code: row for row in rows}
    assert by_code["chas_renter_eli_burden_gt30"].value == Decimal("0.65")
    assert by_code["chas_renter_eli_burden_gt50"].value == Decimal("0.25")
    assert by_code["chas_renter_eli_burden_gt30"].geo_code == "22019003300"


@pytest.mark.asyncio
async def test_zillow_zip_series_and_no_county_fallback(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://files\.zillowstatic\.com/research/public_csvs/zori/.*").mock(
            return_value=httpx.Response(200, text=_zillow_csv())
        )
        respx.get(url__regex=r"https://files\.zillowstatic\.com/research/public_csvs/zhvi/.*").mock(
            return_value=httpx.Response(200, text=_zillow_csv())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in ZillowResearchAdapter(client).fetch(sulphur_geo, None)]
    zori = [row for row in rows if row.metric_code == "zori_index"]
    assert zori
    assert zori[-1].value == Decimal("120")
    assert all(row.geo_type == "zcta" and row.geo_code == "70665" for row in rows)
    missing = sulphur_geo.model_copy(update={"zcta": "00000"})
    with respx.mock:
        respx.get(url__regex=r"https://files\.zillowstatic\.com/.*").mock(
            return_value=httpx.Response(200, text=_zillow_csv())
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError, match="not on Zillow Research"):
                _ = [obs async for obs in ZillowResearchAdapter(client).fetch(missing, None)]
    no_zip = sulphur_geo.model_copy(update={"zcta": None})
    with respx.mock:
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError, match="not filled from county"):
                _ = [obs async for obs in ZillowResearchAdapter(client).fetch(no_zip, None)]


@pytest.mark.asyncio
async def test_fema_pa_400_does_not_zero_declarations(sulphur_geo: GeoKeySet) -> None:
    decls = {
        "DisasterDeclarationsSummaries": [
            {"iaProgramDeclared": True, "ihProgramDeclared": False, "paProgramDeclared": True},
            {"iaProgramDeclared": False, "paProgramDeclared": True},
        ]
    }
    with respx.mock:
        respx.get(url__regex=r"https://www\.fema\.gov/api/open/v2/DisasterDeclarationsSummaries.*").mock(
            return_value=httpx.Response(200, json=decls)
        )
        respx.get(url__regex=r"https://www\.fema\.gov/api/open/v2/PublicAssistanceFundedProjectsDetails.*").mock(
            return_value=httpx.Response(400, json={"error": "bad filter"})
        )
        respx.get(url__regex=r"https://www\.fema\.gov/api/open/v2/HousingAssistanceOwners.*").mock(
            return_value=httpx.Response(400, json={"error": "bad filter"})
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in FemaDisastersAdapter(client).fetch(sulphur_geo, None)]
    by_code = {row.metric_code: row.value for row in rows}
    assert by_code["fema_disaster_count"] == Decimal("2")
    assert by_code["fema_ia_declared_count"] == Decimal("1")
    assert by_code["fema_pa_declared_count"] == Decimal("2")
    assert "fema_pa_federal_obligated" not in by_code


@pytest.mark.asyncio
async def test_noaa_storm_events_last_files(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/").mock(
            return_value=httpx.Response(200, text=_noaa_index())
        )
        respx.get(url__regex=r"https://www\.ncei\.noaa\.gov/pub/data/swdi/stormevents/csvfiles/StormEvents_details.*").mock(
            return_value=httpx.Response(200, content=_noaa_gzip())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in NoaaStormEventsAdapter(client).fetch(sulphur_geo, None)]
    by_code = {row.metric_code: row.value for row in rows}
    assert by_code["noaa_storm_event_count"] == Decimal("4")
    assert by_code["noaa_damage_property_usd"] == Decimal("2010000")
