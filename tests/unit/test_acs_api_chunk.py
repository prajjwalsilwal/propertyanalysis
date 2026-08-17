"""Census ACS API get= column cap is 50; chunk requests under that limit."""

from __future__ import annotations

from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from deal_engine.adapters.census_acs import ACS_VARIABLES, CensusACSAdapter
from deal_engine.types import GeoKeySet
from tests.conftest import _acs_api_table, _acs_summary_files, _tract_gazetteer_zip


def test_acs_api_urls_never_exceed_fifty_get_columns() -> None:
    adapter = CensusACSAdapter(httpx.AsyncClient(), api_key="test-key")
    urls = adapter._api_urls("11001")
    assert len(urls) >= 2
    seen_vars: set[str] = set()
    for url in urls:
        query = parse_qs(urlparse(url).query)
        get_cols = query["get"][0].split(",")
        assert len(get_cols) <= 50
        assert get_cols[0] == "NAME"
        for col in get_cols[1:]:
            assert col.endswith("E") or col.endswith("M")
            seen_vars.add(col[:-1])
    expected = {var for var, _code, _unit, _desc in ACS_VARIABLES}
    assert seen_vars == expected


@pytest.mark.asyncio
async def test_acs_api_chunked_fetch_yields_every_metric(sulphur_geo: GeoKeySet) -> None:
    full = _acs_api_table()
    header, row = full[0], full[1]
    api_calls = {"n": 0}

    def _chunk_response(request: httpx.Request) -> httpx.Response:
        api_calls["n"] += 1
        wanted = request.url.params["get"].split(",")
        out_header = list(wanted)
        out_row = [row[header.index(col)] for col in wanted]
        return httpx.Response(200, json=[out_header, out_row])

    with respx.mock:
        for table, body in _acs_summary_files().items():
            respx.get(url__regex=rf"https://www2\.census\.gov/.*/acsdt5y2023-{table}\.dat").mock(
                return_value=httpx.Response(200, text=body)
            )
        respx.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_tracts_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_tract_gazetteer_zip()))
        respx.get("https://api.census.gov/data/2023/acs/acs5").mock(side_effect=_chunk_response)
        async with httpx.AsyncClient() as client:
            adapter = CensusACSAdapter(client, api_key="test-key")
            api_rows = [obs async for obs in adapter._fetch_api(sulphur_geo)]
    codes = {obs.metric_code for obs in api_rows}
    expected_codes = {code for _var, code, _unit, _desc in ACS_VARIABLES}
    assert codes == expected_codes
    pop = next(obs for obs in api_rows if obs.metric_code == "acs_total_pop")
    assert pop.value == Decimal("2000")
    assert api_calls["n"] >= 2
