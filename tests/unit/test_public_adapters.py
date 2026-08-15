from __future__ import annotations

import gzip
from datetime import date
from decimal import Decimal

import httpx
import pytest
import respx
from pydantic import ValidationError

from deal_engine.adapters.bls_laus import BlsLausAdapter, laus_series_id
from deal_engine.adapters.census_bps import CensusBpsAdapter
from deal_engine.adapters.fema_nri import FemaNriAdapter
from deal_engine.adapters.hud_lihtc import HudLihtcAdapter
from deal_engine.adapters.irs_migration import IrsMigrationAdapter
from deal_engine.adapters.lehd_lodes import LehdLodesAdapter
from deal_engine.completeness import derived_geo_coverage_failures, live_gate_failures
from deal_engine.constants import CHECK_LIVE_MIN_COMPLETENESS
from deal_engine.geo.distance import haversine_meters
from deal_engine.types import GeoKeySet, SmokeResult


def test_laus_series_id_is_deterministic() -> None:
    assert laus_series_id("22019", "03") == "LAUCN220190000000003"
    assert laus_series_id("22019", "06") == "LAUCN220190000000006"


def test_smoke_result_rejects_legacy_blocked_status() -> None:
    with pytest.raises(ValidationError):
        SmokeResult(ok=False, status="BLOCKED", detail="legacy")  # type: ignore[arg-type]


def test_live_gates_reject_empty_store_and_zero_row_success() -> None:
    completeness = {
        "overall_fraction": 0.0,
        "layers": {
            "geo": {"fraction": 0.0},
            "census": {"fraction": 0.0},
            "labor": {"fraction": 0.0},
            "hud": {"fraction": 0.0},
            "risk": {"fraction": 0.0},
            "flows": {"fraction": 0.0},
            "satellite": {"fraction": 0.0},
            "derived": {"fraction": 0.0},
        },
    }
    failures = live_gate_failures(
        completeness,
        [{"adapter": "census_bps", "status": "SUCCESS", "rows_written": 0}],
    )
    assert any("overall completeness" in item for item in failures)
    assert any("layer geo" in item for item in failures)
    assert any("census_bps reported SUCCESS with zero rows" in item for item in failures)
    assert CHECK_LIVE_MIN_COMPLETENESS == pytest.approx(0.60)


def test_live_gates_reject_acs_county_only() -> None:
    completeness = {
        "overall_fraction": 0.9,
        "layers": {
            "geo": {"fraction": 1.0},
            "census": {"fraction": 1.0},
            "labor": {"fraction": 1.0},
            "hud": {"fraction": 1.0},
            "risk": {"fraction": 1.0},
            "flows": {"fraction": 1.0},
            "satellite": {"fraction": 0.0},
            "derived": {"fraction": 1.0},
        },
    }
    failures = live_gate_failures(
        completeness,
        [{"adapter": "census_acs", "status": "SUCCESS", "rows_written": 12}],
        observations=[
            {"metric_code": "acs_total_pop", "geo_type": "county"},
            {"metric_code": "acs_median_gross_rent", "geo_type": "county"},
        ],
    )
    assert any("acs_total_pop" in item for item in failures)
    assert any("tract-level" in item for item in failures)
    tract_only = live_gate_failures(
        completeness,
        [{"adapter": "census_acs", "status": "SUCCESS", "rows_written": 12}],
        observations=[
            {"metric_code": "acs_total_pop", "geo_type": "county", "geo_code": "22019"},
            {"metric_code": "acs_total_pop", "geo_type": "tract", "geo_code": "22019003300"},
        ],
    )
    assert any("ring-level" in item for item in tract_only)


def test_derived_geo_coverage_fails_when_ring_inputs_lack_derived() -> None:
    failures = derived_geo_coverage_failures(
        [
            {"metric_code": "acs_occupied_units", "geo_type": "county", "geo_code": "22019", "value": "1000"},
            {"metric_code": "acs_renter_occupied", "geo_type": "county", "geo_code": "22019", "value": "400"},
            {"metric_code": "acs_occupied_units", "geo_type": "ring", "geo_code": "1mi", "value": "100"},
            {"metric_code": "acs_renter_occupied", "geo_type": "ring", "geo_code": "1mi", "value": "40"},
            {"metric_code": "renter_share", "geo_type": "county", "geo_code": "22019", "value": "0.4"},
        ]
    )
    assert any("renter_share" in item and "1mi" in item for item in failures)


def test_derived_geo_coverage_skips_zero_rent_burden_denom() -> None:
    burden_inputs = [
        {"metric_code": "acs_rent_burden_universe", "geo_type": "county", "geo_code": "22019", "value": "100"},
        {
            "metric_code": "acs_rent_burden_not_computed",
            "geo_type": "county",
            "geo_code": "22019",
            "value": "100",
        },
        {"metric_code": "acs_rent_burden_30_34", "geo_type": "county", "geo_code": "22019", "value": "0"},
        {"metric_code": "acs_rent_burden_35_39", "geo_type": "county", "geo_code": "22019", "value": "0"},
        {"metric_code": "acs_rent_burden_40_49", "geo_type": "county", "geo_code": "22019", "value": "0"},
        {"metric_code": "acs_rent_burden_50_plus", "geo_type": "county", "geo_code": "22019", "value": "0"},
    ]
    assert derived_geo_coverage_failures(burden_inputs) == []
    computable = [
        {**row, "value": "10"} if row["metric_code"] == "acs_rent_burden_not_computed" else row
        for row in burden_inputs
    ]
    failures = derived_geo_coverage_failures(computable)
    assert any("rent_burden_gt30" in item and "22019" in item for item in failures)
    assert any("rent_burden_gt50" in item and "22019" in item for item in failures)


def test_derived_geo_coverage_does_not_require_supply_pct_at_ring() -> None:
    failures = derived_geo_coverage_failures(
        [
            {"metric_code": "bps_mf_units_t36m", "geo_type": "county", "geo_code": "22019", "value": "1008"},
            {"metric_code": "acs_renter_occupied", "geo_type": "county", "geo_code": "22019", "value": "21371"},
            {"metric_code": "acs_renter_occupied", "geo_type": "ring", "geo_code": "1mi", "value": "371"},
            {
                "metric_code": "supply_pct_renter_stock_t36m",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "0.047",
            },
        ]
    )
    assert failures == []
    completeness = {
        "overall_fraction": 0.9,
        "layers": {
            "geo": {"fraction": 1.0},
            "census": {"fraction": 1.0},
            "labor": {"fraction": 1.0},
            "hud": {"fraction": 1.0},
            "risk": {"fraction": 1.0},
            "flows": {"fraction": 1.0},
            "satellite": {"fraction": 0.0},
            "derived": {"fraction": 1.0},
        },
    }
    failures = live_gate_failures(
        completeness,
        [{"adapter": "census_bps", "status": "UNFINISHED", "rows_written": 0}],
    )
    assert failures == ["census_bps is UNFINISHED (not a valid stopping state)"]


def test_haversine_zero_at_same_point() -> None:
    assert haversine_meters(30.24, -93.37, 30.24, -93.37) == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_laus_skips_dash_months(sulphur_geo: GeoKeySet) -> None:
    payload = {
        "status": "REQUEST_SUCCEEDED",
        "Results": {
            "series": [
                {
                    "seriesID": "LAUCN220190000000003",
                    "data": [
                        {"year": "2025", "period": "M11", "value": "-"},
                        {"year": "2025", "period": "M12", "value": "4.1"},
                    ],
                },
                {
                    "seriesID": "LAUCN220190000000004",
                    "data": [{"year": "2025", "period": "M12", "value": "2100"}],
                },
                {
                    "seriesID": "LAUCN220190000000005",
                    "data": [{"year": "2025", "period": "M12", "value": "48000"}],
                },
                {
                    "seriesID": "LAUCN220190000000006",
                    "data": [{"year": "2025", "period": "M12", "value": "50100"}],
                },
            ]
        },
    }
    with respx.mock:
        respx.post("https://api.bls.gov/publicAPI/v2/timeseries/data/").mock(
            return_value=httpx.Response(200, json=payload)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in BlsLausAdapter(client).fetch(sulphur_geo, None)]
    rate = next(obs for obs in rows if obs.metric_code == "laus_unemp_rate")
    assert rate.value == Decimal("4.1")
    assert rate.period_end == date(2025, 12, 31)


@pytest.mark.asyncio
async def test_bps_sums_multifamily_and_t36m(sulphur_geo: GeoKeySet) -> None:
    def body(year: str, mf: str) -> str:
        return (
            "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,5+ units\n"
            "Date,State,County,Code,Code,Name,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value\n"
            f"{year},22,019,3,7,Calcasieu Parish,1,1,1,0,{mf},1,0,0,0,0,0,0\n"
        )

    with respx.mock:
        respx.get("https://www2.census.gov/econ/bps/County/co2023a.txt").mock(
            return_value=httpx.Response(200, text=body("2023", "10"))
        )
        respx.get("https://www2.census.gov/econ/bps/County/co2024a.txt").mock(
            return_value=httpx.Response(200, text=body("2024", "5"))
        )
        respx.get("https://www2.census.gov/econ/bps/County/co2025a.txt").mock(
            return_value=httpx.Response(200, text=body("2025", "20"))
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in CensusBpsAdapter(client).fetch(sulphur_geo, None)]
    annual = {
        obs.vintage: obs.value for obs in rows if obs.metric_code == "bps_mf_units"
    }
    t36 = next(obs for obs in rows if obs.metric_code == "bps_mf_units_t36m")
    assert annual == {"2023": Decimal("10"), "2024": Decimal("5"), "2025": Decimal("20")}
    assert t36.value == Decimal("35")


@pytest.mark.asyncio
async def test_nri_maps_score_and_rating(sulphur_geo: GeoKeySet) -> None:
    payload = {
        "features": [
            {
                "attributes": {
                    "STCOFIPS": "22019",
                    "RISK_SCORE": 95.7,
                    "RISK_RATNG": "Relatively High",
                    "EAL_SCORE": 80.1,
                }
            }
        ]
    }
    with respx.mock:
        respx.get("https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/National_Risk_Index_Counties/FeatureServer/0/query").mock(
            return_value=httpx.Response(200, json=payload)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in FemaNriAdapter(client).fetch(sulphur_geo, None)]
    score = next(obs for obs in rows if obs.metric_code == "nri_score")
    rating = next(obs for obs in rows if obs.metric_code == "nri_rating")
    assert score.value == Decimal("95.7")
    assert rating.value_text == "Relatively High"
    assert score.retrieval_url.startswith("https://services.arcgis.com/")


@pytest.mark.asyncio
async def test_irs_uses_us_foreign_total_row(sulphur_geo: GeoKeySet) -> None:
    inflow = (
        "y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi\n"
        "22,019,01,001,AL,Autauga County,5,8,1000\n"
        "22,019,96,000,US,Total Migration-US and Foreign,100,200,5000000\n"
    )
    outflow = (
        "y1_statefips,y1_countyfips,y2_statefips,y2_countyfips,y2_state,y2_countyname,n1,n2,agi\n"
        "22,019,01,001,AL,Autauga County,3,4,500\n"
        "22,019,96,000,US,Total Migration-US and Foreign,40,80,2000000\n"
    )
    with respx.mock:
        respx.get("https://www.irs.gov/pub/irs-soi/countyinflow2223.csv").mock(
            return_value=httpx.Response(200, text=inflow)
        )
        respx.get("https://www.irs.gov/pub/irs-soi/countyoutflow2223.csv").mock(
            return_value=httpx.Response(200, text=outflow)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in IrsMigrationAdapter(client).fetch(sulphur_geo, None)]
    agi = next(obs for obs in rows if obs.metric_code == "irs_inflow_agi")
    returns = next(obs for obs in rows if obs.metric_code == "irs_inflow_returns")
    out_agi = next(obs for obs in rows if obs.metric_code == "irs_outflow_agi")
    net_returns = next(obs for obs in rows if obs.metric_code == "net_migration_returns")
    assert agi.value == Decimal("5000000")
    assert returns.value == Decimal("100")
    assert out_agi.value == Decimal("2000000")
    assert net_returns.value == Decimal("60")


@pytest.mark.asyncio
async def test_lodes_sums_only_subject_county(sulphur_geo: GeoKeySet) -> None:
    wac_text = (
        "w_geocode,C000,CNS04,CNS07\n"
        "220190033003000,25,10,5\n"
        "220190033003001,15,4,2\n"
        "220010000000000,9,9,9\n"
    )
    rac_text = (
        "h_geocode,C000,CNS04,CNS07\n"
        "220190033003000,30,8,12\n"
        "220010000000000,7,1,1\n"
    )
    with respx.mock:
        respx.get("https://lehd.ces.census.gov/data/lodes/LODES8/la/wac/la_wac_S000_JT00_2023.csv.gz").mock(
            return_value=httpx.Response(200, content=gzip.compress(wac_text.encode("utf-8")))
        )
        respx.get("https://lehd.ces.census.gov/data/lodes/LODES8/la/rac/la_rac_S000_JT00_2023.csv.gz").mock(
            return_value=httpx.Response(200, content=gzip.compress(rac_text.encode("utf-8")))
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in LehdLodesAdapter(client).fetch(sulphur_geo, None)]
    work = next(obs for obs in rows if obs.metric_code == "lodes_jobs_at_work")
    home = next(obs for obs in rows if obs.metric_code == "lodes_jobs_at_home")
    wac_cns = {
        obs.value_text: obs.value
        for obs in rows
        if obs.metric_code == "lodes_jobs_by_naics"
    }
    rac_cns = {
        obs.value_text: obs.value
        for obs in rows
        if obs.metric_code == "lodes_residents_by_naics"
    }
    assert work.value == Decimal("40")
    assert home.value == Decimal("30")
    assert wac_cns["23"] == Decimal("14")
    assert rac_cns["23"] == Decimal("8")


@pytest.mark.asyncio
async def test_lihtc_counts_only_ring(sulphur_geo: GeoKeySet) -> None:
    from tests.conftest import _lihtc_zip

    with respx.mock:
        respx.get("https://www.huduser.gov/portal/datasets/lihtc/LIHTCPUB.zip").mock(
            return_value=httpx.Response(200, content=_lihtc_zip())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudLihtcAdapter(client).fetch(sulphur_geo, None)]
    count = next(obs for obs in rows if obs.metric_code == "lihtc_property_count_3mi")
    units = next(obs for obs in rows if obs.metric_code == "lihtc_units_3mi")
    assert count.value == Decimal("1")
    assert units.value == Decimal("80")
    ring_units = {
        obs.geo_code: obs.value
        for obs in rows
        if obs.metric_code == "lihtc_units" and obs.geo_type == "ring"
    }
    assert ring_units["1mi"] == Decimal("80")
    assert ring_units["3mi"] == Decimal("80")
    assert ring_units["5mi"] == Decimal("80")
