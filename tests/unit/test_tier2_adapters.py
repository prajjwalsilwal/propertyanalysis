"""Tier 2 adapters: QWI, HMDA, FDIC SOD, USDA 515, LaDOTD AADT, BLS OES."""

from __future__ import annotations

import gzip
from decimal import Decimal

import httpx
import pytest
import respx
from tests.conftest import _aadt_payload, _qwi_gzip, _usda_515_xlsx

from deal_engine.adapters.bls_oes import BlsOesAdapter, oes_series_id
from deal_engine.adapters.fdic_sod import FdicSodAdapter
from deal_engine.adapters.hmda import HmdaAdapter
from deal_engine.adapters.ladotd_aadt import LadotdAadtAdapter
from deal_engine.adapters.lehd_qwi import LehdQwiAdapter
from deal_engine.adapters.usda_rd_515 import UsdaRd515Adapter
from deal_engine.constants import OES_DATATYPE_EMPLOYMENT, OES_OCC_ALL, OES_POST_URL
from deal_engine.errors import AdapterBlockedError
from deal_engine.types import GeoKeySet


@pytest.mark.asyncio
async def test_qwi_latest_county_totals(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://lehd.ces.census.gov/data/qwi/latest_release/la/qwi_la_sa_f_gc_ns_op_u.csv.gz").mock(
            return_value=httpx.Response(200, content=_qwi_gzip())
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in LehdQwiAdapter(client).fetch(sulphur_geo, None)]
    by_code = {row.metric_code: row for row in rows}
    assert by_code["qwi_emp"].value == Decimal("90000")
    assert by_code["qwi_earn_s"].value == Decimal("4200")
    assert by_code["qwi_turnover_s"].value == Decimal("0.09")
    assert by_code["qwi_emp"].geo_type == "county"
    assert by_code["qwi_emp"].vintage == "2024Q4"


@pytest.mark.asyncio
async def test_hmda_originations_are_volume_not_rate(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://ffiec\.cfpb\.gov/v2/data-browser-api/view/aggregations.*").mock(
            return_value=httpx.Response(
                200, json={"aggregations": [{"count": 2826, "sum": 580140000, "actions_taken": "1"}]}
            )
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HmdaAdapter(client).fetch(sulphur_geo, None)]
    by_code = {row.metric_code: row for row in rows}
    assert by_code["hmda_originations"].value == Decimal("2826")
    assert by_code["hmda_origination_dollars"].value == Decimal("580140000")
    assert by_code["hmda_originations"].geo_code == "22019"


@pytest.mark.asyncio
async def test_fdic_sod_sums_branch_deposits(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://api\.fdic\.gov/banks/sod.*").mock(
            return_value=httpx.Response(
                200,
                json={
                    "meta": {"total": 2},
                    "data": [
                        {"data": {"DEPSUMBR": 100, "YEAR": 2025}},
                        {"data": {"DEPSUMBR": 50, "YEAR": 2025}},
                    ],
                },
            )
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in FdicSodAdapter(client).fetch(sulphur_geo, None)]
    by_code = {row.metric_code: row for row in rows}
    assert by_code["fdic_branch_count"].value == Decimal("2")
    assert by_code["fdic_deposits_usd"].value == Decimal("150")


@pytest.mark.asyncio
async def test_usda_515_excludes_514_and_counts_3mi(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.sc.egov.usda.gov/data/MFH_section_515.html").mock(
            return_value=httpx.Response(
                200,
                text='<a href="files/MFH_Section_515/ActiveProjects/USDA_RD_MFH_Active_Projects-2026-07-17.xlsx">x</a>',
            )
        )
        respx.get(
            "https://www.sc.egov.usda.gov/data/files/MFH_Section_515/ActiveProjects/"
            "USDA_RD_MFH_Active_Projects-2026-07-17.xlsx"
        ).mock(return_value=httpx.Response(200, content=_usda_515_xlsx()))
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in UsdaRd515Adapter(client).fetch(sulphur_geo, None)]
    ring = {row.metric_code: row for row in rows if row.geo_type == "ring"}
    county = {row.metric_code: row for row in rows if row.geo_type == "county"}
    assert county["usda_515_properties"].value == Decimal("1")
    assert ring["usda_515_properties"].value == Decimal("1")
    assert ring["usda_515_units"].value == Decimal("40")
    assert ring["usda_515_properties"].subject_address == sulphur_geo.address


@pytest.mark.asyncio
async def test_usda_515_404_is_blocked(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.sc.egov.usda.gov/data/MFH_section_515.html").mock(
            return_value=httpx.Response(404, text="missing")
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError, match="HTTP 404"):
                _ = [obs async for obs in UsdaRd515Adapter(client).fetch(sulphur_geo, None)]


@pytest.mark.asyncio
async def test_aadt_picks_nearest_in_ring(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(
            url__regex=r"https://maps\.dotd\.la\.gov/road/rest/services/Roads_and_Highways_OpenData/FeatureServer/52/query.*"
        ).mock(return_value=httpx.Response(200, json=_aadt_payload()))
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in LadotdAadtAdapter(client).fetch(sulphur_geo, None)]
    assert len(rows) == 1
    assert rows[0].value == Decimal("12000")
    assert rows[0].value_text == "019_S BEGLIS PKWY_1"
    assert rows[0].geo_code == "3mi"
    assert rows[0].subject_address == sulphur_geo.address


@pytest.mark.asyncio
async def test_oes_msa_wages_not_filled_from_county(sulphur_geo: GeoKeySet) -> None:
    series_emp = oes_series_id(sulphur_geo.cbsa, OES_OCC_ALL, OES_DATATYPE_EMPLOYMENT)
    with respx.mock:
        respx.post(OES_POST_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "status": "REQUEST_SUCCEEDED",
                    "Results": {
                        "series": [
                            {
                                "seriesID": series_emp,
                                "data": [{"year": "2025", "period": "A01", "value": "101690"}],
                            }
                        ]
                    },
                },
            )
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in BlsOesAdapter(client).fetch(sulphur_geo, None)]
    assert rows[0].geo_type == "cbsa"
    assert rows[0].geo_code == "29340"
    assert rows[0].value == Decimal("101690")
    missing = sulphur_geo.model_copy(update={"cbsa": ""})
    with respx.mock:
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError, match="not filled from county"):
                _ = [obs async for obs in BlsOesAdapter(client).fetch(missing, None)]


@pytest.mark.asyncio
async def test_qwi_empty_gzip_is_blocked(sulphur_geo: GeoKeySet) -> None:
    empty = gzip.compress(b"geography,sex,agegrp,industry,year,quarter,Emp\n")
    with respx.mock:
        respx.get("https://lehd.ces.census.gov/data/qwi/latest_release/la/qwi_la_sa_f_gc_ns_op_u.csv.gz").mock(
            return_value=httpx.Response(200, content=empty)
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError, match="no totals"):
                _ = [obs async for obs in LehdQwiAdapter(client).fetch(sulphur_geo, None)]
