from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest
import respx

from deal_engine.adapters.bls_qcew import BlsQcewAdapter
from deal_engine.adapters.census_acs import CensusACSAdapter
from deal_engine.adapters.census_table import parse_census_table
from deal_engine.adapters.usgs_elevation import UsgsElevationAdapter
from deal_engine.errors import UnexpectedPayloadError
from deal_engine.types import GeoKeySet


def test_census_table_rejects_non_list() -> None:
    with pytest.raises(UnexpectedPayloadError):
        parse_census_table({"not": "a table"})


def test_census_table_parses_header_and_rows() -> None:
    rows = parse_census_table([["NAME", "B01003_001E"], ["Calcasieu Parish, Louisiana", "210000"]])
    assert rows[0]["B01003_001E"] == "210000"


@pytest.mark.asyncio
async def test_usgs_fetch_yields_sourced_elevation(sulphur_geo: GeoKeySet) -> None:
    payload = {"location": {"x": sulphur_geo.lon, "y": sulphur_geo.lat}, "value": 16.4, "units": "Feet"}
    with respx.mock:
        respx.get("https://epqs.nationalmap.gov/v1/json").mock(return_value=httpx.Response(200, json=payload))
        async with httpx.AsyncClient() as client:
            adapter = UsgsElevationAdapter(client)
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    assert len(rows) == 1
    assert rows[0].value == Decimal("16.4")
    assert rows[0].retrieval_url.startswith("https://epqs.nationalmap.gov/")
    assert rows[0].metric_code == "elevation_ft"


@pytest.mark.asyncio
async def test_acs_fetch_maps_estimates_and_moe(sulphur_geo: GeoKeySet) -> None:
    table = [
        ["NAME", "B01003_001E", "B01003_001M", "B11001_001E", "B11001_001M"],
        ["Calcasieu Parish, Louisiana", "210123", "412", "80000", "200"],
    ]
    # Adapter requests many columns; respx matches by host+path.
    with respx.mock:
        respx.get("https://api.census.gov/data/2023/acs/acs5").mock(
            return_value=httpx.Response(200, json=table)
        )
        async with httpx.AsyncClient() as client:
            adapter = CensusACSAdapter(client, api_key="test-key")
            # The fixture table is missing later columns — parse_census_table will still
            # accept it because we mock the exact JSON. Mapping uses .get => empty => SUPPRESSED.
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    pop = next(obs for obs in rows if obs.metric_code == "acs_total_pop")
    assert pop.value == Decimal("210123")
    assert pop.moe == Decimal("412")
    assert pop.retrieval_url.startswith("https://api.census.gov/")
    assert pop.period_start == date(2019, 1, 1)


@pytest.mark.asyncio
async def test_qcew_maps_total_and_construction(sulphur_geo: GeoKeySet) -> None:
    csv_body = (
        "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
        "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages\n"
        "22019,0,10,70,0,2024,4,,1,1,1,50000,1\n"
        "22019,0,23,70,0,2024,4,,1,1,1,4000,1\n"
    )
    with respx.mock:
        respx.get("https://data.bls.gov/cew/data/api/2024/4/area/22019.csv").mock(
            return_value=httpx.Response(200, text=csv_body)
        )
        async with httpx.AsyncClient() as client:
            adapter = BlsQcewAdapter(client)
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    totals = [obs for obs in rows if obs.metric_code == "qcew_emp_total"]
    construction = [obs for obs in rows if obs.metric_code == "qcew_emp_23"]
    assert totals[0].value == Decimal("50000")
    assert construction[0].value == Decimal("4000")
@pytest.mark.asyncio
async def test_nfhl_maps_flood_zone(sulphur_geo: GeoKeySet) -> None:
    from deal_engine.adapters.fema_nfhl import FemaNfhlAdapter

    payload = {"features": [{"attributes": {"FLD_ZONE": "X", "ZONE_SUBTY": "AREA OF MINIMAL FLOOD HAZARD", "SFHA_TF": "F"}}]}
    with respx.mock:
        respx.get("https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query").mock(
            return_value=httpx.Response(200, json=payload)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in FemaNfhlAdapter(client).fetch(sulphur_geo, None)]
    zone = next(obs for obs in rows if obs.metric_code == "flood_zone")
    assert zone.value_text == "X"
    assert zone.retrieval_url.startswith("https://hazards.fema.gov/")


@pytest.mark.asyncio
async def test_echo_counts_facilities(sulphur_geo: GeoKeySet) -> None:
    from deal_engine.adapters.epa_echo import EpaEchoAdapter

    payload = {
        "Results": {
            "Message": "Success",
            "QueryRows": "2",
            "Facilities": [
                {"FacSNCFlg": "N"},
                {"FacSNCFlg": "Y"},
            ],
        }
    }
    with respx.mock:
        respx.get("https://echodata.epa.gov/echo/echo_rest_services.get_facility_info").mock(
            return_value=httpx.Response(200, json=payload)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in EpaEchoAdapter(client).fetch(sulphur_geo, None)]
    count = next(obs for obs in rows if obs.metric_code == "echo_facility_count_3mi")
    snc = next(obs for obs in rows if obs.metric_code == "echo_snc_count_3mi")
    assert count.value == Decimal("2")
    assert snc.value == Decimal("1")


@pytest.mark.asyncio
async def test_every_completeness_layer_adapter_is_registered() -> None:
    from deal_engine.adapters import create_adapters
    from deal_engine.completeness import LAYERS

    async with httpx.AsyncClient() as client:
        codes = {adapter.code for adapter in create_adapters(client)}
    expected = {code for group in LAYERS.values() for code in group if code != "derived"}
    assert expected <= codes
