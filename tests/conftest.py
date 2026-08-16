from __future__ import annotations

import asyncio
import gzip
import io
import json
import os
import sys
import zipfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import respx
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.db.engine import apply_schema, make_engine, reset_analytics_store
from deal_engine.types import GeoKeySet

# psycopg async cannot use Windows ProactorEventLoop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "http"


def load_fixture(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def sulphur_geo() -> GeoKeySet:
    return GeoKeySet(
        address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        matched_address="2877 S BEGLIS PKWY, SULPHUR, LA, 70665",
        lat=30.20972774378,
        lon=-93.358472313245,
        state="22",
        county="22019",
        place="2212840",
        tract="22019003300",
        block="220190033003000",
        cbsa="29340",
        zcta="70665",
        school_district="2200330",
        market_place="2273640",
        names={"county": "Calcasieu Parish", "place": "Carlyss CDP"},
        retrieval_url="https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress",
        retrieved_at_iso="2026-08-15T00:00:00+00:00",
    )


@pytest.fixture
def geocoder_mock() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        router.get("https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress").mock(
            side_effect=_geocoder_side_effect
        )
        router.route().mock(return_value=httpx.Response(404, text="unmocked in test"))
        yield router


@pytest.fixture
def ingest_http_mock() -> Iterator[respx.MockRouter]:
    """Mock every public adapter so e2e/replicate cannot pass on an empty store."""
    with respx.mock(assert_all_called=False) as router:
        router.get("https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress").mock(
            side_effect=_geocoder_side_effect
        )
        router.get(url__regex=r"https://api\.census\.gov/data/2023/acs/acs5.*").mock(
            return_value=httpx.Response(200, json=_acs_api_table())
        )
        router.get(url__regex=r"https://www2\.census\.gov/programs-surveys/acs/summary_file/.*/$").mock(
            return_value=httpx.Response(200, text="<html>index</html>")
        )
        for table, body in _acs_summary_files().items():
            router.get(
                url__regex=rf"https://www2\.census\.gov/programs-surveys/acs/summary_file/.*/acsdt5y2023-{table}\.dat"
            ).mock(return_value=httpx.Response(200, text=body))
        router.get(
            url__regex=r"https://www2\.census\.gov/programs-surveys/popest/datasets/.*/co-est2024-alldata\.csv"
        ).mock(return_value=httpx.Response(200, text=_pep_csv()))
        router.get(
            url__regex=r"https://www2\.census\.gov/programs-surveys/popest/datasets/.*/cities/totals/sub-est2024_\d+\.csv"
        ).mock(return_value=httpx.Response(200, text=_pep_place_csv()))
        router.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_place_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_gazetteer_zip()))
        router.get(
            url__regex=r"https://www2\.census\.gov/geo/docs/maps-data/data/gazetteer/.*/2020_Gaz_tracts_national\.zip"
        ).mock(return_value=httpx.Response(200, content=_tract_gazetteer_zip()))
        router.get(url__regex=r"https://www2\.census\.gov/econ/bps/County/co\d{4}a\.txt").mock(
            side_effect=_bps_side_effect
        )
        router.get(url__regex=r"https://data\.bls\.gov/cew/data/api/\d+/\d/area/\d+\.csv").mock(
            side_effect=_qcew_side_effect
        )
        router.post("https://api.bls.gov/publicAPI/v2/timeseries/data/").mock(side_effect=_laus_side_effect)
        router.get("https://apps.bea.gov/api/data").mock(return_value=httpx.Response(200, json={"BEAAPI": {}}))
        router.get(url__regex=r"https://www\.huduser\.gov/hudapi/public/fmr/data/.*").mock(
            return_value=httpx.Response(401, json={"error": "missing token"})
        )
        router.get(url__regex=r"https://www\.huduser\.gov/hudapi/public/il/data/.*").mock(
            return_value=httpx.Response(401, json={"error": "missing token"})
        )
        router.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/fmr/fmr\d+/FY\d+_FMRs\.xlsx").mock(
            return_value=httpx.Response(200, content=_fmr_xlsx())
        )
        router.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/il/il\d+/Section8-FY\d+\.xlsx").mock(
            return_value=httpx.Response(200, content=_il_xlsx())
        )
        router.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/mtsp/.*\.xlsx").mock(
            return_value=httpx.Response(200, content=_mtsp_xlsx())
        )
        router.get("https://www.huduser.gov/portal/datasets/lihtc/LIHTCPUB.zip").mock(
            return_value=httpx.Response(200, content=_lihtc_zip())
        )
        router.get(url__regex=r"https://www\.huduser\.gov/portal/datasets/pictures/files/.*").mock(
            return_value=httpx.Response(200, content=_picture_zip())
        )
        router.get(url__regex=r"https://hazards\.fema\.gov/arcgis/rest/services/public/NFHL/MapServer/28/query.*").mock(
            return_value=httpx.Response(
                200,
                json={
                    "features": [
                        {
                            "attributes": {
                                "FLD_ZONE": "X",
                                "ZONE_SUBTY": "AREA OF MINIMAL FLOOD HAZARD",
                                "SFHA_TF": "F",
                            }
                        }
                    ]
                },
            )
        )
        router.get(
            url__regex=r"https://services\.arcgis\.com/.*/National_Risk_Index_Counties/FeatureServer/0/query.*"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "features": [
                        {
                            "attributes": {
                                "STCOFIPS": "22019",
                                "RISK_SCORE": 95.7,
                                "RISK_RATNG": "Relatively High",
                                "EAL_SCORE": 80.1,
                                "HRCN_RISKS": 88.2,
                                "HRCN_EALT": 12000000,
                                "SWND_RISKS": 70.4,
                                "SWND_EALT": 2100000,
                                "CFLD_RISKS": 40.1,
                                "CFLD_EALT": 800000,
                                "IFLD_RISKS": 55.0,
                                "IFLD_EALT": 1500000,
                            }
                        }
                    ]
                },
            )
        )
        router.get(url__regex=r"https://echodata\.epa\.gov/echo/echo_rest_services\.get_facility_info.*").mock(
            return_value=httpx.Response(
                200,
                json={
                    "Results": {
                        "Message": "Success",
                        "QueryRows": "3",
                        "TRIRows": "1",
                        "Facilities": [
                            {"FacMapIcon": "air-MN-ok.png", "TRIFlag": "N"},
                            {"FacMapIcon": "air-MJ-ok.png", "TRIFlag": "N"},
                            {"FacMapIcon": "tri-MN-ok.png", "TRIFlag": "Y"},
                        ],
                    }
                },
            )
        )
        router.get("https://epqs.nationalmap.gov/v1/json").mock(
            return_value=httpx.Response(
                200, json={"location": {"x": -93.37, "y": 30.24}, "value": 13.67, "units": "Feet"}
            )
        )
        router.get(url__regex=r"https://lehd\.ces\.census\.gov/data/lodes/LODES8/.*/wac/.*\.csv\.gz").mock(
            return_value=httpx.Response(200, content=_lodes_gzip(home=False))
        )
        router.get(url__regex=r"https://lehd\.ces\.census\.gov/data/lodes/LODES8/.*/rac/.*\.csv\.gz").mock(
            return_value=httpx.Response(200, content=_lodes_gzip(home=True))
        )
        router.get("https://www.irs.gov/pub/irs-soi/countyinflow2223.csv").mock(
            return_value=httpx.Response(200, text=_irs_csv())
        )
        router.get("https://www.irs.gov/pub/irs-soi/countyoutflow2223.csv").mock(
            return_value=httpx.Response(200, text=_irs_outflow_csv())
        )
        router.get("https://planetarycomputer.microsoft.com/api/stac/v1/collections").mock(
            return_value=httpx.Response(200, json={"collections": [{"id": "sentinel-2-l2a"}]})
        )
        router.get("https://www.hud.gov/hud-partners/multifamily-preservation").mock(
            return_value=httpx.Response(
                200,
                text=(
                    '<a href="/sites/dfiles/Housing/documents/contractrenewaallcontracts.xls">c</a>'
                    '<a href="/sites/dfiles/Housing/documents/activeportfoliopropdata.xlsx">p</a>'
                ),
            )
        )
        router.get("https://www.hud.gov/sites/dfiles/Housing/documents/activeportfoliopropdata.xlsx").mock(
            return_value=httpx.Response(200, content=_hud_mf_property_xlsx())
        )
        router.get("https://www.hud.gov/sites/dfiles/Housing/documents/contractrenewaallcontracts.xls").mock(
            return_value=httpx.Response(200, content=_hud_mf_contract_xlsx())
        )
        router.get("https://www.huduser.gov/portal/datasets/cp/2018thru2022-140-csv.zip").mock(
            return_value=httpx.Response(200, content=_chas_zip())
        )
        router.get(url__regex=r"https://files\.zillowstatic\.com/research/public_csvs/zori/.*").mock(
            return_value=httpx.Response(200, text=_zillow_csv())
        )
        router.get(url__regex=r"https://files\.zillowstatic\.com/research/public_csvs/zhvi/.*").mock(
            return_value=httpx.Response(200, text=_zillow_csv())
        )
        router.get(url__regex=r"https://www\.fema\.gov/api/open/v2/DisasterDeclarationsSummaries.*").mock(
            return_value=httpx.Response(
                200,
                json={
                    "DisasterDeclarationsSummaries": [
                        {"iaProgramDeclared": True, "paProgramDeclared": True},
                        {"iaProgramDeclared": False, "paProgramDeclared": True},
                    ]
                },
            )
        )
        router.get(url__regex=r"https://www\.fema\.gov/api/open/v2/PublicAssistanceFundedProjectsDetails.*").mock(
            return_value=httpx.Response(
                200,
                json={"PublicAssistanceFundedProjectsDetails": [{"federalShareObligated": 1000}]},
            )
        )
        router.get(url__regex=r"https://www\.fema\.gov/api/open/v2/HousingAssistanceOwners.*").mock(
            return_value=httpx.Response(
                200,
                json={"HousingAssistanceOwners": [{"totalApprovedIhpAmount": 500}]},
            )
        )
        router.get("https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/").mock(
            return_value=httpx.Response(
                200,
                text=(
                    '<a href="StormEvents_details-ftp_v1.0_d2024_c20260728.csv.gz">2024</a>'
                    '<a href="StormEvents_details-ftp_v1.0_d2025_c20260728.csv.gz">2025</a>'
                ),
            )
        )
        router.get(
            url__regex=r"https://www\.ncei\.noaa\.gov/pub/data/swdi/stormevents/csvfiles/StormEvents_details.*"
        ).mock(return_value=httpx.Response(200, content=_noaa_gzip()))
        router.get(url__regex=r"https://lehd\.ces\.census\.gov/data/qwi/latest_release/.*").mock(
            return_value=httpx.Response(200, content=_qwi_gzip())
        )
        router.get(url__regex=r"https://ffiec\.cfpb\.gov/v2/data-browser-api/view/aggregations.*").mock(
            return_value=httpx.Response(
                200,
                json={"aggregations": [{"count": 10, "sum": 1000000, "actions_taken": "1"}]},
            )
        )
        router.get(url__regex=r"https://api\.fdic\.gov/banks/sod.*").mock(
            return_value=httpx.Response(
                200,
                json={
                    "meta": {"total": 1},
                    "data": [{"data": {"DEPSUMBR": 50000, "NAMEFULL": "Test Bank", "YEAR": 2025}}],
                },
            )
        )
        router.get("https://www.sc.egov.usda.gov/data/MFH_section_515.html").mock(
            return_value=httpx.Response(
                200,
                text='<a href="files/MFH_Section_515/ActiveProjects/USDA_RD_MFH_Active_Projects-2026-07-17.xlsx">x</a>',
            )
        )
        router.get(
            url__regex=r"https://www\.sc\.egov\.usda\.gov/data/files/MFH_Section_515/ActiveProjects/.*"
        ).mock(return_value=httpx.Response(200, content=_usda_515_xlsx()))
        router.get(
            url__regex=r"https://maps\.dotd\.la\.gov/road/rest/services/Roads_and_Highways_OpenData/FeatureServer/52.*"
        ).mock(return_value=httpx.Response(200, json=_aadt_payload()))
        router.route().mock(return_value=httpx.Response(404, text="unmocked in test"))
        yield router


def _geocoder_side_effect(request: httpx.Request) -> httpx.Response:
    params = dict(request.url.params)
    address = params.get("address", "")
    extra = "layers" in params
    if "Monroe" in address:
        name = "census_geocoder_monroe_extra.json" if extra else "census_geocoder_monroe_default.json"
    else:
        name = "census_geocoder_extra.json" if extra else "census_geocoder_default.json"
    return httpx.Response(200, json=load_fixture(name))


def _acs_estimate(var: str) -> str:
    """B25070 not-computed must be below universe or rent-burden denom is zero."""
    return {
        "B25070_007": "20",
        "B25070_008": "15",
        "B25070_009": "10",
        "B25070_010": "25",
        "B25070_011": "10",
        "B25070_E007": "20",
        "B25070_E008": "15",
        "B25070_E009": "10",
        "B25070_E010": "25",
        "B25070_E011": "10",
        "B25002_001": "200",
        "B25002_E001": "200",
        "B25002_003": "20",
        "B25002_E003": "20",
        "B25024_001": "100",
        "B25024_E001": "100",
        "B25024_007": "10",
        "B25024_E007": "10",
        "B25024_008": "10",
        "B25024_E008": "10",
        "B25024_009": "10",
        "B25024_E009": "10",
        "B25024_010": "10",
        "B25024_E010": "10",
        "B25034_001": "100",
        "B25034_E001": "100",
        "B25034_002": "10",
        "B25034_E002": "10",
        "B25034_003": "10",
        "B25034_E003": "10",
        "B25034_004": "10",
        "B25034_E004": "10",
        "B01003_001": "2000",
        "B01003_E001": "2000",
    }.get(var, "100")


def _acs_api_table() -> list[list[str]]:
    header = ["NAME"]
    row = ["Calcasieu Parish, Louisiana"]
    for var in (
        "B01003_001",
        "B11001_001",
        "B25003_001",
        "B25003_003",
        "B25070_001",
        "B25070_007",
        "B25070_008",
        "B25070_009",
        "B25070_010",
        "B25070_011",
        "B19013_001",
        "B25064_001",
        "B25119_002",
        "B25119_003",
        "B25002_001",
        "B25002_003",
        "B25024_001",
        "B25024_007",
        "B25024_008",
        "B25024_009",
        "B25024_010",
        "B25034_001",
        "B25034_002",
        "B25034_003",
        "B25034_004",
    ):
        header.extend([f"{var}E", f"{var}M"])
        row.extend([_acs_estimate(var), "1"])
    return [header, row]


def _acs_summary_files() -> dict[str, str]:
    files: dict[str, str] = {}
    specs = {
        "b01003": ["B01003_E001", "B01003_M001"],
        "b11001": ["B11001_E001", "B11001_M001"],
        "b25003": ["B25003_E001", "B25003_M001", "B25003_E003", "B25003_M003"],
        "b25070": [
            "B25070_E001",
            "B25070_M001",
            "B25070_E007",
            "B25070_M007",
            "B25070_E008",
            "B25070_M008",
            "B25070_E009",
            "B25070_M009",
            "B25070_E010",
            "B25070_M010",
            "B25070_E011",
            "B25070_M011",
        ],
        "b19013": ["B19013_E001", "B19013_M001"],
        "b25064": ["B25064_E001", "B25064_M001"],
        "b25119": ["B25119_E002", "B25119_M002", "B25119_E003", "B25119_M003"],
        "b25002": ["B25002_E001", "B25002_M001", "B25002_E003", "B25002_M003"],
        "b25024": [
            "B25024_E001",
            "B25024_M001",
            "B25024_E007",
            "B25024_M007",
            "B25024_E008",
            "B25024_M008",
            "B25024_E009",
            "B25024_M009",
            "B25024_E010",
            "B25024_M010",
        ],
        "b25034": [
            "B25034_E001",
            "B25034_M001",
            "B25034_E002",
            "B25034_M002",
            "B25034_E003",
            "B25034_M003",
            "B25034_E004",
            "B25034_M004",
        ],
    }
    for table, cols in specs.items():
        header = "|".join(["GEO_ID", *cols])
        values = "|".join(_acs_estimate(col) for col in cols)
        files[table] = "\n".join(
            [
                header,
                f"0500000US22019|{values}",
                f"0500000US22073|{values}",
                f"1400000US22019003300|{values}",
                f"1400000US22019002800|{values}",
                f"1400000US22073000100|{values}",
            ]
        )
    return files


def _pep_csv() -> str:
    years = ",".join(f"POPESTIMATE{year}" for year in (2020, 2021, 2022, 2023, 2024))
    pops = ",".join(["200000", "201000", "202000", "203000", "204000"])
    return (
        f"SUMLEV,STATE,COUNTY,STNAME,CTYNAME,ESTIMATESBASE2020,{years}\n"
        f"050,22,019,Louisiana,Calcasieu Parish,216785,{pops}\n"
        f"050,22,073,Louisiana,Ouachita Parish,160368,{pops}\n"
    )


def _pep_place_csv() -> str:
    return (
        "SUMLEV,STATE,COUNTY,PLACE,NAME,STNAME,ESTIMATESBASE2020,POPESTIMATE2020\n"
        "162,22,000,73640,Sulphur city,Louisiana,21826,21819\n"
        "157,22,019,73640,Sulphur city,Louisiana,21826,21819\n"
        "162,22,000,12840,Carlyss CDP,Louisiana,5000,4990\n"
        "162,22,000,51410,Monroe city,Louisiana,47702,47700\n"
    )


def _gazetteer_zip() -> bytes:
    header = (
        "USPS\tGEOID\tANSICODE\tNAME\tLSAD\tFUNCSTAT\tALAND\tAWATER\t"
        "ALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG\n"
    )
    sulphur = (
        "LA\t2273640\t02405540\tSulphur city\t25\tA\t29056325\t42041\t"
        "11.219\t0.016\t30.229792\t-93.356343\n"
    )
    carlyss = (
        "LA\t2212840\t02404980\tCarlyss CDP\t57\tS\t1\t1\t"
        "8.0\t0.1\t30.1767427\t-93.376\n"
    )
    monroe = (
        "LA\t2251410\t02404700\tMonroe city\t25\tA\t1\t1\t"
        "20.0\t1.0\t32.509\t-92.119\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("2020_Gaz_place_national.txt", header + sulphur + carlyss + monroe)
    return buf.getvalue()


def _tract_gazetteer_zip() -> bytes:
    header = (
        "USPS\tGEOID\tANSICODE\tNAME\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\t"
        "INTPTLAT\tINTPTLONG\n"
    )
    # Centroid at the Beglis subject so 1/3/5-mile rings include this tract in fixtures.
    sulphur_tract = (
        "LA\t22019003300\t\tCensus Tract 33\t1\t1\t2.5\t0.1\t"
        "30.20972774378\t-93.358472313245\n"
    )
    monroe_tract = (
        "LA\t22073000100\t\tCensus Tract 1\t1\t1\t3.0\t0.1\t"
        "32.509\t-92.119\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("2020_Gaz_tracts_national.txt", header + sulphur_tract + monroe_tract)
    return buf.getvalue()


def _xlsx_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

    def col_letter(index: int) -> str:
        return chr(65 + index)

    def cell(ref: str, text: str) -> str:
        if text.isdigit():
            return f'<c r="{ref}"><v>{text}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'

    header_cells = "".join(cell(f"{col_letter(i)}1", name) for i, name in enumerate(headers))
    body = [f'<row r="1">{header_cells}</row>']
    for ridx, values in enumerate(rows, start=2):
        cells = "".join(cell(f"{col_letter(i)}{ridx}", value) for i, value in enumerate(values))
        body.append(f'<row r="{ridx}">{cells}</row>')
    sheet = f'<?xml version="1.0"?><worksheet xmlns="{ns}"><sheetData>{"".join(body)}</sheetData></worksheet>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _fmr_xlsx() -> bytes:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

    def cell(ref: str, text: str, numeric: bool = False) -> str:
        if numeric:
            return f'<c r="{ref}"><v>{text}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'

    sheet = (
        f'<?xml version="1.0"?><worksheet xmlns="{ns}"><sheetData>'
        "<row r=\"1\">"
        f"{cell('A1', 'fips')}{cell('B1', 'fmr_0')}{cell('C1', 'fmr_1')}"
        f"{cell('D1', 'fmr_2')}{cell('E1', 'fmr_3')}{cell('F1', 'fmr_4')}"
        f"{cell('G1', 'countyname')}</row>"
        "<row r=\"2\">"
        f"{cell('A2', '2201999999')}{cell('B2', '921', True)}{cell('C2', '928', True)}"
        f"{cell('D2', '1217', True)}{cell('E2', '1459', True)}{cell('F2', '1611', True)}"
        f"{cell('G2', 'Calcasieu Parish')}</row>"
        "<row r=\"3\">"
        f"{cell('A3', '2207399999')}{cell('B3', '800', True)}{cell('C3', '810', True)}"
        f"{cell('D3', '1000', True)}{cell('E3', '1200', True)}{cell('F3', '1400', True)}"
        f"{cell('G3', 'Ouachita Parish')}</row>"
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _il_xlsx() -> bytes:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

    def cell(ref: str, text: str, numeric: bool = False) -> str:
        if numeric:
            return f'<c r="{ref}"><v>{text}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'

    sheet = (
        f'<?xml version="1.0"?><worksheet xmlns="{ns}"><sheetData>'
        "<row r=\"1\">"
        f"{cell('A1', 'fips')}{cell('B1', 'County_Name')}{cell('C1', 'median2026')}"
        f"{cell('D1', 'l50_4')}</row>"
        "<row r=\"2\">"
        f"{cell('A2', '2201999999')}{cell('B2', 'Calcasieu Parish')}"
        f"{cell('C2', '93000', True)}{cell('D2', '46500', True)}</row>"
        "<row r=\"3\">"
        f"{cell('A3', '2207399999')}{cell('B3', 'Ouachita Parish')}"
        f"{cell('C3', '70000', True)}{cell('D3', '35000', True)}</row>"
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _mtsp_xlsx() -> bytes:
    """Minimal FY2026 MTSP income-averaging sheet with published Calcasieu person limits."""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

    def col_letter(index: int) -> str:
        n = index + 1
        letters: list[str] = []
        while n:
            n, rem = divmod(n - 1, 26)
            letters.append(chr(65 + rem))
        return "".join(reversed(letters))

    def cell(ref: str, text: str, numeric: bool = False) -> str:
        if numeric:
            return f'<c r="{ref}"><v>{text}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'

    headers = ["fips"]
    for prefix in ("lim50_26p", "Lim60_26p", "Lim80_IA_26p"):
        headers.extend(f"{prefix}{n}" for n in range(1, 9))
    calcasieu = [
        "2201999999",
        "32550",
        "37200",
        "41850",
        "46500",
        "50250",
        "53950",
        "57700",
        "61400",
        "39060",
        "44640",
        "50220",
        "55800",
        "60300",
        "64740",
        "69240",
        "73680",
        "52080",
        "59520",
        "66960",
        "74400",
        "80400",
        "86320",
        "92320",
        "98240",
    ]
    ouachita = ["2207399999"] + ["1000"] * 24
    rows_xml = ["<row r=\"1\">"]
    for i, header in enumerate(headers):
        rows_xml.append(cell(f"{col_letter(i)}1", header))
    rows_xml.append("</row>")
    for ridx, values in enumerate((calcasieu, ouachita), start=2):
        rows_xml.append(f'<row r="{ridx}">')
        for i, value in enumerate(values):
            rows_xml.append(cell(f"{col_letter(i)}{ridx}", value, numeric=(i > 0)))
        rows_xml.append("</row>")
    sheet = (
        f'<?xml version="1.0"?><worksheet xmlns="{ns}"><sheetData>'
        f"{''.join(rows_xml)}</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _bps_side_effect(request: httpx.Request) -> httpx.Response:
    year = request.url.path.split("/")[-1][2:6]
    header = (
        "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,5+ units,,,"
        "1-unit rep,,,2-units rep,,,3-4 units rep,,, 5+units rep\n"
        "Date,State,County,Code,Code,Name,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,"
        "Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value\n"
        "\n"
    )
    # 2-unit units=20, 3-4 units=0, 5+ units=0 => MF 20
    row_22019 = f"{year},22,019,3,7,Calcasieu Parish,448,448,1,10,20,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0\n"
    row_22073 = f"{year},22,073,3,7,Ouachita Parish,100,100,1,0,4,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0\n"
    return httpx.Response(200, text=header + row_22019 + row_22073)


def _qcew_side_effect(request: httpx.Request) -> httpx.Response:
    fips = request.url.path.split("/")[-1].replace(".csv", "")
    if fips == "US000":
        csv_body = (
            "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
            "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages\n"
            "US000,5,10,11,0,2025,4,,1,1,1,1000000,1\n"
            "US000,5,23,14,0,2025,4,,1,1,1,80000,1\n"
            "US000,5,31,14,0,2025,4,,1,1,1,120000,1\n"
        )
        return httpx.Response(200, text=csv_body)
    csv_body = (
        "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
        "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages\n"
        f"{fips},0,10,70,0,2025,4,,1,1,1,50000,1\n"
        f"{fips},5,10,71,0,2025,4,,1,1,1,40000,1\n"
        f"{fips},5,23,74,0,2025,4,,1,1,1,4000,1\n"
        f"{fips},5,31,74,0,2025,4,,1,1,1,6000,1\n"
        f"{fips},5,62,74,0,2025,4,,1,1,1,8000,1\n"
    )
    return httpx.Response(200, text=csv_body)


def _laus_side_effect(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content.decode("utf-8")) if request.content else {}
    series_ids = body.get("seriesid") or []
    series = []
    for series_id in series_ids:
        if str(series_id).startswith("OEUM"):
            series.append(
                {
                    "seriesID": series_id,
                    "data": [{"year": "2025", "period": "A01", "value": "101690", "periodName": "Annual"}],
                }
            )
            continue
        series.append(
            {
                "seriesID": series_id,
                "data": [
                    {"year": "2025", "period": "M11", "value": "-", "periodName": "November"},
                    {"year": "2025", "period": "M12", "value": "4.1", "periodName": "December"},
                ],
            }
        )
    return httpx.Response(200, json={"status": "REQUEST_SUCCEEDED", "Results": {"series": series}})


def _picture_zip() -> bytes:
    csv_text = (
        "code,program,total_units,spending_per_month,spending_per_month_2,hh_income\n"
        "22019003300,1,140,210,890,18500\n"
        "22019003300,3,95,180,920,16200\n"
        "22019,1,4100,240,800,22000\n"
        "22019,3,2100,200,850,19000\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("TRACT.csv", csv_text)
    return buf.getvalue()


def _hud_mf_property_xlsx() -> bytes:
    return _xlsx_bytes(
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
                "2877 S Beglis Pkwy",
                "Sulphur",
                "70665",
                "30.20972774378",
                "-93.358472313245",
                "40",
                "Y",
                "22019003300",
            ]
        ],
    )


def _hud_mf_contract_xlsx() -> bytes:
    return _xlsx_bytes(
        ["property_id", "program_type_name", "assisted_units_count", "tracs_current_expiration_date"],
        [["8001", "HAP", "40", "2028-01-15"]],
    )


def _chas_zip() -> bytes:
    csv_text = (
        "source,sumlevel,geoid,name,st,cnty,T8_est69,T8_est73,T8_est76\n"
        "2018thru2022,140,1400000US22019003300,Tract,22,019,100,40,25\n"
        "2018thru2022,140,1400000US22073000100,Other,22,073,80,10,5\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("140/Table8.csv", csv_text)
    return buf.getvalue()


def _zillow_csv() -> str:
    return (
        "RegionID,RegionName,StateName,2024-01-31,2024-02-29,2025-12-31\n"
        "1,70665,LA,100,110,120\n"
        "2,71201,LA,90,91,92\n"
    )


def _noaa_gzip() -> bytes:
    csv_text = (
        "STATE,CZ_FIPS,DAMAGE_PROPERTY\n"
        "LOUISIANA,19,5.00K\n"
        "LOUISIANA,019,1.00M\n"
        "TEXAS,201,9.00M\n"
    )
    return gzip.compress(csv_text.encode("utf-8"))


def _qwi_gzip() -> bytes:
    csv_text = (
        "geography,sex,agegrp,industry,year,quarter,Emp,EarnS,TurnOvrS\n"
        "22001,0,A00,00,2024,4,10,100,0.1\n"
        "22019,0,A00,00,2023,4,80000,4000,0.08\n"
        "22019,0,A00,00,2024,4,90000,4200,0.09\n"
        "22019,1,A00,00,2024,4,40000,4100,0.09\n"
    )
    return gzip.compress(csv_text.encode("utf-8"))


def _usda_515_xlsx() -> bytes:
    return _xlsx_bytes(
        [
            "Latitude",
            "Longitude",
            "State_County_FIPS_Code",
            "Project_Name",
            "Project_Size",
            "Labor_Housing_Type",
        ],
        [
            ["30.20972774378", "-93.358472313245", "22019", "Near Subject", "40", "0"],
            ["32.5", "-92.1", "22073", "Monroe", "20", "0"],
            ["30.21", "-93.36", "22019", "Farm Labor", "8", "1"],
        ],
    )


def _aadt_payload() -> dict[str, object]:
    return {
        "features": [
            {
                "attributes": {"AADT": 12000, "RouteID": "019_S BEGLIS PKWY_1", "DataYear": 2024},
                "geometry": {"paths": [[[-93.3585, 30.2097]]]},
            },
            {
                "attributes": {"AADT": 500, "RouteID": "019_FAR_1", "DataYear": 2024},
                "geometry": {"paths": [[[-93.0, 30.0]]]},
            },
        ]
    }


def _lihtc_zip() -> bytes:
    csv_text = (
        "latitude,longitude,n_units,yr_pis\n"
        "30.20972774378,-93.358472313245,80,2018\n"
        "32.509,-92.119,40,2012\n"
        "0,0,10,1990\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("LIHTCPUB.csv", csv_text)
    return buf.getvalue()


def _lodes_gzip(*, home: bool = False) -> bytes:
    geocode = "h_geocode" if home else "w_geocode"
    csv_text = (
        f"{geocode},C000,CNS04,CNS07\n"
        "220190033003000,25,10,5\n"
        "220730001001000,40,4,2\n"
        "220010000000000,9,1,1\n"
    )
    return gzip.compress(csv_text.encode("utf-8"))


def _irs_csv() -> str:
    header = "y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi\n"
    return (
        header
        + "22,019,96,000,US,Total Migration-US and Foreign,100,200,5000000\n"
        + "22,019,01,001,AL,Autauga County,5,8,1000\n"
        + "22,073,96,000,US,Total Migration-US and Foreign,80,160,4000000\n"
    )


def _irs_outflow_csv() -> str:
    header = "y1_statefips,y1_countyfips,y2_statefips,y2_countyfips,y2_state,y2_countyname,n1,n2,agi\n"
    return (
        header
        + "22,019,96,000,US,Total Migration-US and Foreign,40,80,2000000\n"
        + "22,019,01,001,AL,Autauga County,3,4,500\n"
        + "22,073,96,000,US,Total Migration-US and Foreign,30,60,1500000\n"
    )


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    env_url = os.environ.get("TEST_DATABASE_URL")
    if env_url:
        yield env_url
        return
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgis/postgis:16-3.4") as container:
        url = container.get_connection_url()
        if url.startswith("postgresql+psycopg2://"):
            url = url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        yield url


@pytest_asyncio.fixture
async def db_engine(postgres_url: str) -> AsyncIterator[AsyncEngine]:
    engine = make_engine(postgres_url)
    await apply_schema(engine)
    async with engine.begin() as conn:
        await reset_analytics_store(conn)
    yield engine
    await engine.dispose()
