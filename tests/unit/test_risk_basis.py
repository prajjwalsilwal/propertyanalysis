"""NRI per-peril fields, SAFMR ZIP-only, NFIP OpenFEMA, LHC pipeline."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
import respx

from deal_engine.adapters.fema_nfip import FemaNfipAdapter
from deal_engine.adapters.fema_nri import FemaNriAdapter
from deal_engine.adapters.hud_basis import HudQctAdapter, HudSafmrAdapter
from deal_engine.adapters.lhc_pipeline import LhcPipelineAdapter
from deal_engine.errors import AdapterBlockedError
from deal_engine.types import GeoKeySet
from deal_engine.xlsx import parse_xlsx_table


@pytest.mark.asyncio
async def test_nri_absent_peril_is_not_zero(sulphur_geo: GeoKeySet) -> None:
    payload = {
        "features": [
            {
                "attributes": {
                    "STCOFIPS": "22019",
                    "RISK_SCORE": 95.7,
                    "RISK_RATNG": "Relatively High",
                    "EAL_SCORE": 80.1,
                    "HRCN_RISKS": 88.2,
                    "HRCN_EALT": 12000000,
                }
            }
        ]
    }
    with respx.mock:
        respx.get(url__regex=r"https://services\.arcgis\.com/.*/query.*").mock(
            return_value=httpx.Response(200, json=payload)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in FemaNriAdapter(client).fetch(sulphur_geo, None)]
    codes = {row.metric_code: row.value for row in rows}
    assert codes["nri_hurricane_eal"] == Decimal("12000000")
    assert "nri_coastal_flood_risk_index" not in codes
    assert all(value != Decimal("0") or code == "nri_eal_score" for code, value in codes.items())


@pytest.mark.asyncio
async def test_nri_arcgis_error_is_blocked(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get(url__regex=r"https://services\.arcgis\.com/.*/query.*").mock(
            return_value=httpx.Response(
                200,
                json={"error": {"code": 400, "message": "Cannot perform query. Invalid query parameters."}},
            )
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError) as exc:
                _ = [obs async for obs in FemaNriAdapter(client).fetch(sulphur_geo, None)]
    assert "Invalid query parameters" in str(exc.value) or "400" in str(exc.value)


@pytest.mark.asyncio
async def test_safmr_does_not_copy_county_fmr(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs.xlsx").mock(
            return_value=httpx.Response(404, text="missing")
        )
        async with httpx.AsyncClient() as client:
            adapter = HudSafmrAdapter(client)
            with pytest.raises(AdapterBlockedError) as exc:
                rows = [obs async for obs in adapter.fetch(sulphur_geo, None)]
                assert not any(obs.metric_code == "hud_safmr_2br" and obs.value == Decimal("1096") for obs in rows)
    assert "not filled from county FMR" in str(exc.value)
    assert "hud_safmr_2br" not in str(exc.value) or "county" in str(exc.value).lower()


@pytest.mark.asyncio
async def test_safmr_zip_row_emits_zip_metric(sulphur_geo: GeoKeySet) -> None:
    from tests.conftest import _xlsx_bytes

    blob = _xlsx_bytes(["zip", "safmr_2br"], [["70665", "1125"], ["70112", "1400"]])
    geo = sulphur_geo.model_copy(update={"zcta": "70665"})
    with respx.mock:
        respx.get("https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs.xlsx").mock(
            return_value=httpx.Response(200, content=blob)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudSafmrAdapter(client).fetch(geo, None)]
    assert len(rows) == 1
    assert rows[0].metric_code == "hud_safmr_2br"
    assert rows[0].geo_type == "zcta"
    assert rows[0].value == Decimal("1125")


@pytest.mark.asyncio
async def test_qct_workbook_flags_tract(sulphur_geo: GeoKeySet) -> None:
    from tests.conftest import _xlsx_bytes

    blob = _xlsx_bytes(["tract"], [["22019003300"], ["22019000100"]])
    with respx.mock:
        respx.get("https://www.huduser.gov/portal/datasets/qct/FY2025_QCT.xlsx").mock(
            return_value=httpx.Response(200, content=blob)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in HudQctAdapter(client).fetch(sulphur_geo, None)]
    assert len(rows) == 1
    assert rows[0].metric_code == "hud_qct"
    assert rows[0].value == Decimal("1")


@pytest.mark.asyncio
async def test_nfip_aggregates_claims(sulphur_geo: GeoKeySet) -> None:
    claims = {
        "FimaNfipClaims": [
            {"amountPaidOnBuildingClaim": "10000", "amountPaidOnContentsClaim": "1000", "censusTract": "22019003300"},
            {"amountPaidOnBuildingClaim": "5000", "repetitiveLossNumber": "2"},
        ]
    }
    policies = {"FimaNfipPolicies": [{}, {}, {}, {}]}
    with respx.mock:
        respx.get(url__regex=r"https://www\.fema\.gov/api/open/v2/FimaNfipClaims.*").mock(
            return_value=httpx.Response(200, json=claims)
        )
        respx.get(url__regex=r"https://www\.fema\.gov/api/open/v2/FimaNfipPolicies.*").mock(
            return_value=httpx.Response(200, json=policies)
        )
        async with httpx.AsyncClient() as client:
            rows = [obs async for obs in FemaNfipAdapter(client).fetch(sulphur_geo, None)]
        claim_urls = [str(call.request.url) for call in respx.calls if "FimaNfipClaims" in str(call.request.url)]
    by_code = {row.metric_code: row for row in rows if row.geo_type == "county"}
    assert by_code["nfip_claims_count"].value == Decimal("2")
    assert by_code["nfip_total_paid"].value == Decimal("16000")
    assert by_code["nfip_policies_in_force"].value == Decimal("4")
    assert by_code["nfip_claims_per_100_policies"].value == Decimal("50.00")
    assert claim_urls
    assert "22019" in claim_urls[0]
    assert "countyCode%20eq%20%27019%27" not in claim_urls[0]


@pytest.mark.asyncio
async def test_nfip_filter_uses_five_digit_county(sulphur_geo: GeoKeySet) -> None:
    adapter = FemaNfipAdapter(httpx.AsyncClient())
    url = adapter._claims_url("LA", sulphur_geo.county)
    assert "22019" in url
    assert "eq '019'" not in url.replace("%27", "'")


@pytest.mark.asyncio
async def test_lhc_parse_failure_is_blocked(sulphur_geo: GeoKeySet) -> None:
    with respx.mock:
        respx.get("https://www.lhc.la.gov/").mock(return_value=httpx.Response(200, text="<html>hello</html>"))
        respx.get("https://www.lhc.la.gov/housing").mock(return_value=httpx.Response(200, text="<html>no awards</html>"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterBlockedError) as exc:
                _ = [obs async for obs in LhcPipelineAdapter(client).fetch(sulphur_geo, None)]
    assert "https://www.lhc.la.gov" in str(exc.value)


def test_xlsx_helper_roundtrip() -> None:
    from tests.conftest import _xlsx_bytes

    blob = _xlsx_bytes(["a", "b"], [["1", "2"]])
    rows = parse_xlsx_table(blob)
    assert rows[0]["a"] == "1"
