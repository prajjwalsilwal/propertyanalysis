"""Golden values from independently published primary sources.

These tests are part of check-live. Provenance invariants prove a number is
traceable. Only these prove it is correct. If a value is off, the parser is
wrong — do not widen the tolerance.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from deal_engine.ingest import IngestSummary

pytestmark = pytest.mark.live

COUNT_TOLERANCE = Decimal("0.02")


def _obs(report: dict[str, Any], metric_code: str, geo_code: str) -> dict[str, Any]:
    matches = [
        row
        for row in report["observations"]
        if row["metric_code"] == metric_code and row["geo_code"] == geo_code
    ]
    assert matches, f"missing {metric_code} for {geo_code}"
    return matches[-1]


def _decimal(row: dict[str, Any]) -> Decimal:
    assert row["value"] is not None, f"{row['metric_code']} has no value"
    return Decimal(str(row["value"]))


def _within_pct(actual: Decimal, expected: Decimal, *, label: str) -> None:
    if expected == 0:
        assert actual == 0, label
        return
    rel = abs(actual - expected) / abs(expected)
    assert rel <= COUNT_TOLERANCE, f"{label}: {actual} vs {expected} rel={rel}"


@pytest.mark.asyncio
async def test_golden_sulphur_city_2020_population(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """Sulphur city 2020 Census estimates base.

    Primary: Census PEP subcounty totals, column ESTIMATESBASE2020.
    File: https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/cities/totals/sub-est2024_22.csv
    Row: SUMLEV=162 STATE=22 PLACE=73640 NAME=Sulphur city ESTIMATESBASE2020=21826
    Looked up 2026-08-15. (Secondary citations of a 21,809 2020 Census count
    are within 2% of this estimates base.)
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "pep_estimates_base_2020", "2273640")
    _within_pct(_decimal(row), Decimal("21826"), label="Sulphur city 2020 pop")


@pytest.mark.asyncio
async def test_golden_calcasieu_2020_population(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """Calcasieu Parish 2020 Census estimates base.

    Primary: Census PEP county totals, column ESTIMATESBASE2020.
    File: https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/counties/totals/co-est2024-alldata.csv
    Row: STATE=22 COUNTY=019 CTYNAME=Calcasieu Parish ESTIMATESBASE2020=216785
    Looked up 2026-08-15.
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "pep_estimates_base_2020", "22019")
    _within_pct(_decimal(row), Decimal("216785"), label="Calcasieu 2020 pop")


@pytest.mark.asyncio
async def test_golden_sulphur_land_area(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """Sulphur city land area.

    Primary: 2020 Census U.S. Gazetteer place file, column ALAND_SQMI.
    Zip: https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_place_national.zip
    Member: 2020_Gaz_place_national.txt
    Row: GEOID=2273640 NAME=Sulphur city ALAND_SQMI=11.219
    Looked up 2026-08-15.
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "land_area_sqmi", "2273640")
    _within_pct(_decimal(row), Decimal("11.219"), label="Sulphur land area sq mi")


@pytest.mark.asyncio
async def test_golden_lake_charles_hmfa_2br_fmr(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """HUD FMR, Lake Charles HMFA, 2-bedroom, current fiscal year.

    Primary: HUD FY2026 FMR workbook, sheet FY26_FMRs, column fmr_2.
    File: https://www.huduser.gov/portal/datasets/fmr/fmr2026/FY26_FMRs.xlsx
    Row: countyname=Calcasieu Parish hud_area_name=Lake Charles, LA HUD Metro FMR Area fmr_2=1217
    Looked up 2026-08-15. Exact match required.
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "fmr_2br", "22019")
    assert _decimal(row) == Decimal("1217")


@pytest.mark.asyncio
async def test_golden_qcew_calcasieu_covered_employment(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """QCEW Calcasieu total covered employment, most recent quarter.

    Area CSV (parser): https://data.bls.gov/cew/data/api/2025/4/area/22019.csv
    own_code=0 industry_code=10 month3_emplvl looked up 2026-08-15 as 89107.

    BLS published county profile (cross-check, employment in thousands):
    https://www.bls.gov/news.release/cewqtr.t01.htm
    Table 1, fourth quarter 2025, Calcasieu, LA December 2025 employment 89.1 thousand = 89100.
    Regional release: https://www.bls.gov/regions/southwest/news-release/2026/countyemploymentandwages_louisiana_20260611.htm
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "qcew_emp_total", "22019")
    _within_pct(_decimal(row), Decimal("89100"), label="QCEW Calcasieu covered employment")


@pytest.mark.asyncio
async def test_golden_bps_mf_t36m_units(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """BPS multifamily units trailing 36 months for Calcasieu.

    Primary annual county files (Units columns, not buildings):
    https://www2.census.gov/econ/bps/County/co2023a.txt — MF units 456
    https://www2.census.gov/econ/bps/County/co2024a.txt — MF units 532
    https://www2.census.gov/econ/bps/County/co2025a.txt — MF units 20
    Sum = 1008. Looked up 2026-08-15. Counts authorized housing units; BPS does
    not split new construction vs post-disaster rebuild.
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "bps_mf_units_t36m", "22019")
    assert _decimal(row) == Decimal("1008")
    annual = {
        obs["vintage"]: _decimal(obs)
        for obs in report["observations"]
        if obs["metric_code"] == "bps_mf_units" and obs["geo_code"] == "22019"
    }
    assert annual["2023"] == Decimal("456")
    assert annual["2024"] == Decimal("532")
    assert annual["2025"] == Decimal("20")


@pytest.mark.asyncio
async def test_golden_lihtc_max_rent_2br_60_matches_published_mtsp(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """LIHTC max gross rent, 2BR at 60% AMI, Lake Charles HMFA.

    Primary: HUD FY2026 MTSP income-averaging workbook
    https://www.huduser.gov/portal/datasets/mtsp/mtsp26/MTSP-IncAvg-Data-FY26.xlsx
    Row: Calcasieu Parish / Lake Charles, LA HUD Metro FMR Area
    Lim60_26p3 (3-person, the 2BR imputed household) = 50220
    Section 42: max gross rent = 0.30 x applicable income limit / 12 = 1255.5
    4-person 60% Lim60_26p4 = 55800; 0.90 x 55800 = 50220, matching published.
    Looked up 2026-08-15. Exact match required.
    """
    _summary, report, _engine = live_sulphur
    row = _obs(report, "lihtc_max_rent_2br_60", "22019")
    assert _decimal(row) == Decimal("1255.5")
    published_3p = next(
        obs
        for obs in report["observations"]
        if obs["metric_code"] == "mtsp_income_limit"
        and obs["geo_code"] == "22019"
        and obs["value_text"] == "60:3"
    )
    published_4p = next(
        obs
        for obs in report["observations"]
        if obs["metric_code"] == "mtsp_income_limit"
        and obs["geo_code"] == "22019"
        and obs["value_text"] == "60:4"
    )
    assert _decimal(published_3p) == Decimal("50220")
    assert _decimal(published_4p) * Decimal("0.90") == _decimal(published_3p)


@pytest.mark.asyncio
async def test_golden_usgs_elevation_place_centroid(
    live_sulphur: tuple[IngestSummary, dict[str, Any], object],
) -> None:
    """USGS 3DEP elevation at the Sulphur city centroid.

    Centroid from the 2020 Gazetteer place file (GEOID 2273640):
    INTPTLAT=30.229792 INTPTLONG=-93.356343
    Zip: https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_place_national.zip

    Primary elevation: USGS EPQS
    https://epqs.nationalmap.gov/v1/json?x=-93.356343&y=30.229792&wkid=4326&units=Feet
    Looked up 2026-08-15: value=14.772739468790641 feet.
    """
    _summary, report, _engine = live_sulphur
    row = next(obs for obs in report["observations"] if obs["metric_code"] == "elevation_ft")
    assert "30.229792" in row["retrieval_url"]
    assert "-93.356343" in row["retrieval_url"]
    _within_pct(_decimal(row), Decimal("14.772739468790641"), label="USGS elevation at centroid")
