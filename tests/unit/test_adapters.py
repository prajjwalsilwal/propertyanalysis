from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest
import respx
from tests.conftest import (
    _acs_api_table,
    _acs_summary_files,
    _fmr_xlsx,
    _gazetteer_zip,
    _il_xlsx,
    _mtsp_xlsx,
    _pep_csv,
    _pep_place_csv,
    _tract_gazetteer_zip,
)

from deal_engine.adapters.bls_qcew import BlsQcewAdapter
from deal_engine.adapters.census_acs import CensusACSAdapter
from deal_engine.adapters.census_pep import CensusPEPAdapter
from deal_engine.adapters.census_table import parse_census_table
from deal_engine.adapters.hud import HudFmrAdapter, HudIlAdapter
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
    payload = {"location": {"x": -93.356343, "y": 30.229792}, "value": 14.77, "units": "Feet"}
    with respx.mock:
        respx.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_place_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_gazetteer_zip()))
        respx.get("https://epqs.nationalmap.gov/v1/json").mock(return_value=httpx.Response(200, json=payload))
        async with httpx.AsyncClient() as client:
            adapter = UsgsElevationAdapter(client)
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    assert len(rows) == 1
    assert rows[0].value == Decimal("14.77")
    assert rows[0].retrieval_url.startswith("https://epqs.nationalmap.gov/")
    assert "30.229792" in rows[0].retrieval_url
    assert rows[0].metric_code == "elevation_ft"


@pytest.mark.asyncio
async def test_acs_www2_maps_estimates_and_moe(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        for table, body in _acs_summary_files().items():
            respx.get(url__regex=rf"https://www2\.census\.gov/.*/acsdt5y2023-{table}\.dat").mock(
                return_value=httpx.Response(200, text=body)
            )
        respx.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_tracts_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_tract_gazetteer_zip()))
        async with httpx.AsyncClient() as client:
            adapter = CensusACSAdapter(client, api_key="")
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    pop = next(obs for obs in rows if obs.metric_code == "acs_total_pop" and obs.geo_type == "county")
    tract_pop = next(obs for obs in rows if obs.metric_code == "acs_total_pop" and obs.geo_type == "tract")
    ring_pop = next(obs for obs in rows if obs.metric_code == "acs_total_pop" and obs.geo_type == "ring")
    renter_inc = next(
        obs for obs in rows if obs.metric_code == "acs_median_hh_income_renter" and obs.geo_type == "county"
    )
    assert pop.value == Decimal("2000")
    assert pop.moe == Decimal("100")
    assert tract_pop.geo_code == "22019003300"
    assert ring_pop.geo_code == "1mi"
    assert ring_pop.value == Decimal("2000")
    assert renter_inc.value == Decimal("100")
    assert pop.retrieval_url.startswith("https://www2.census.gov/")
    assert pop.period_start == date(2019, 1, 1)
    assert "CENSUS_API_KEY" in adapter.discrepancy_markdown
    vacancy = next(obs for obs in rows if obs.metric_code == "acs_vacancy_rate" and obs.geo_type == "county")
    five = next(obs for obs in rows if obs.metric_code == "acs_units_5plus_share" and obs.geo_type == "county")
    twenty = next(obs for obs in rows if obs.metric_code == "acs_units_20plus_share" and obs.geo_type == "ring")
    built = next(
        obs for obs in rows if obs.metric_code == "acs_year_built_2000_later_share" and obs.geo_type == "tract"
    )
    assert vacancy.value == Decimal("0.1")
    assert five.value == Decimal("0.4")
    assert twenty.value == Decimal("0.2")
    assert built.value == Decimal("0.3")
    assert "USPS" not in vacancy.metric_code
    assert vacancy.retrieval_url.startswith("https://www2.census.gov/")


@pytest.mark.asyncio
async def test_acs_dual_path_agree_keeps_www2(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        for table, body in _acs_summary_files().items():
            respx.get(url__regex=rf"https://www2\.census\.gov/.*/acsdt5y2023-{table}\.dat").mock(
                return_value=httpx.Response(200, text=body)
            )
        respx.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_tracts_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_tract_gazetteer_zip()))
        respx.get("https://api.census.gov/data/2023/acs/acs5").mock(
            return_value=httpx.Response(200, json=_acs_api_table())
        )
        async with httpx.AsyncClient() as client:
            adapter = CensusACSAdapter(client, api_key="test-key")
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    pop = next(obs for obs in rows if obs.metric_code == "acs_total_pop" and obs.geo_type == "county")
    assert pop.value == Decimal("2000")
    assert pop.retrieval_url.startswith("https://www2.census.gov/")
    assert "agree" in adapter.discrepancy_markdown.lower()


@pytest.mark.asyncio
async def test_acs_dual_path_mismatch_is_failed(sulphur_geo: GeoKeySet) -> None:
    api_table = _acs_api_table()
    api_table[1][1] = "99999"
    with respx.mock:
        for table, body in _acs_summary_files().items():
            respx.get(url__regex=rf"https://www2\.census\.gov/.*/acsdt5y2023-{table}\.dat").mock(
                return_value=httpx.Response(200, text=body)
            )
        respx.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_tracts_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_tract_gazetteer_zip()))
        respx.get("https://api.census.gov/data/2023/acs/acs5").mock(
            return_value=httpx.Response(200, json=api_table)
        )
        async with httpx.AsyncClient() as client:
            adapter = CensusACSAdapter(client, api_key="test-key")
            with pytest.raises(UnexpectedPayloadError, match="disagree"):
                _ = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    assert "FAILED" in adapter.discrepancy_markdown


@pytest.mark.asyncio
async def test_qcew_maps_total_construction_and_private(sulphur_geo: GeoKeySet) -> None:
    county_csv = (
        "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
        "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages\n"
        "22019,0,10,70,0,2025,4,,1,1,1,50000,1\n"
        "22019,5,10,71,0,2025,4,,1,1,1,40000,1\n"
        "22019,5,23,74,0,2025,4,,1,1,1,4000,1\n"
        "22019,5,62,74,0,2025,4,,1,1,1,8000,1\n"
    )
    us_csv = (
        "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
        "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages\n"
        "US000,5,10,11,0,2025,4,,1,1,1,1000000,1\n"
        "US000,5,23,14,0,2025,4,,1,1,1,80000,1\n"
    )
    with respx.mock:
        respx.get("https://data.bls.gov/cew/data/api/2025/4/area/22019.csv").mock(
            return_value=httpx.Response(200, text=county_csv)
        )
        respx.get("https://data.bls.gov/cew/data/api/2025/4/area/US000.csv").mock(
            return_value=httpx.Response(200, text=us_csv)
        )
        async with httpx.AsyncClient() as client:
            adapter = BlsQcewAdapter(client)
            rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
    totals = [obs for obs in rows if obs.metric_code == "qcew_emp_total"]
    construction = [obs for obs in rows if obs.metric_code == "qcew_emp_23"]
    private = [obs for obs in rows if obs.metric_code == "qcew_emp_private_total"]
    us_total = [obs for obs in rows if obs.metric_code == "qcew_emp_us_total"]
    assert totals[0].value == Decimal("50000")
    assert construction[0].value == Decimal("4000")
    assert private[0].value == Decimal("40000")
    assert us_total[0].value == Decimal("1000000")
    assert us_total[0].geo_type == "nation"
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
            "QueryRows": "3",
            "Facilities": [
                {"FacMapIcon": "air-MN-ok.png", "TRIFlag": "N"},
                {"FacMapIcon": "air-MJ-ok.png", "TRIFlag": "N"},
                {"FacMapIcon": "tri-MN-ok.png", "TRIFlag": "Y"},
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
    major = next(obs for obs in rows if obs.metric_code == "echo_major_source_count_3mi")
    tri = next(obs for obs in rows if obs.metric_code == "echo_tri_reporter_count_3mi")
    assert count.value == Decimal("3")
    assert major.value == Decimal("1")
    assert tri.value == Decimal("1")


@pytest.mark.asyncio
async def test_pep_emits_2020_base_place_and_land_area(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(
            url__regex=r"https://www2\.census\.gov/programs-surveys/popest/datasets/.*/co-est2024-alldata\.csv"
        ).mock(return_value=httpx.Response(200, text=_pep_csv()))
        respx.get(
            url__regex=r"https://www2\.census\.gov/programs-surveys/popest/datasets/.*/cities/totals/sub-est2024_\d+\.csv"
        ).mock(return_value=httpx.Response(200, text=_pep_place_csv()))
        respx.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_place_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_gazetteer_zip()))
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in CensusPEPAdapter(client).fetch(sulphur_geo, None)]
    county_base = next(
        obs
        for obs in rows
        if obs.metric_code == "pep_estimates_base_2020" and obs.geo_type == "county"
    )
    place_base = next(
        obs
        for obs in rows
        if obs.metric_code == "pep_estimates_base_2020" and obs.geo_type == "place"
    )
    land = next(obs for obs in rows if obs.metric_code == "land_area_sqmi")
    assert county_base.value == Decimal("216785")
    assert place_base.value == Decimal("21826")
    assert land.value == Decimal("11.219")
    assert land.retrieval_url.startswith("https://www2.census.gov/")


@pytest.mark.asyncio
async def test_hud_fmr_api_400_falls_back_to_xlsx(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.huduser.gov/hudapi/public/fmr/data/2201999999").mock(
            return_value=httpx.Response(400, text="bad entity")
        )
        respx.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/fmr/.*\.xlsx").mock(
            return_value=httpx.Response(200, content=_fmr_xlsx())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudFmrAdapter(client, token="tok").fetch(sulphur_geo, None)]
    two_br = next(obs for obs in rows if obs.metric_code == "fmr_2br")
    assert two_br.value == Decimal("1217")


@pytest.mark.asyncio
async def test_hud_fmr_xlsx_without_token(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/fmr/.*\.xlsx").mock(
            return_value=httpx.Response(200, content=_fmr_xlsx())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudFmrAdapter(client, token="").fetch(sulphur_geo, None)]
    two_br = next(obs for obs in rows if obs.metric_code == "fmr_2br")
    assert two_br.value == Decimal("1217")
    assert two_br.retrieval_url.startswith("https://www.huduser.gov/")


@pytest.mark.asyncio
async def test_hud_il_emits_published_mtsp_person_limits(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/il/.*\.xlsx").mock(
            return_value=httpx.Response(200, content=_il_xlsx())
        )
        respx.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/mtsp/.*\.xlsx").mock(
            return_value=httpx.Response(200, content=_mtsp_xlsx())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudIlAdapter(client, token="").fetch(sulphur_geo, None)]
    median = next(obs for obs in rows if obs.metric_code == "il_median_family")
    limits = {
        obs.value_text: obs.value for obs in rows if obs.metric_code == "mtsp_income_limit"
    }
    assert median.value == Decimal("93000")
    assert limits["50:4"] == Decimal("46500")
    assert limits["60:3"] == Decimal("50220")
    assert limits["80:3"] == Decimal("66960")


@pytest.mark.asyncio
async def test_every_completeness_layer_adapter_is_registered() -> None:
    from deal_engine.adapters import create_adapters
    from deal_engine.completeness import LAYERS

    async with httpx.AsyncClient() as client:
        codes = {adapter.code for adapter in create_adapters(client)}
    expected = {code for group in LAYERS.values() for code in group if code != "derived"}
    assert expected <= codes
