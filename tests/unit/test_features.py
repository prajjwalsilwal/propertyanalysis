from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from deal_engine.features.compute import compute_derived
from deal_engine.types import GeoKeySet, Observation


def _acs(
    geo: GeoKeySet,
    code: str,
    value: str,
    *,
    geo_type: str = "county",
    geo_code: str | None = None,
) -> Observation:
    return Observation(
        geo_type=geo_type,
        geo_code=geo_code or geo.county,
        metric_code=code,
        period_start=date(2019, 1, 1),
        period_end=date(2023, 12, 31),
        value=Decimal(value),
        vintage="acs5_2023",
        retrieval_url="https://api.census.gov/data/2023/acs/acs5",
        subject_address=geo.address if geo_type == "ring" else None,
    )


def _mtsp(geo: GeoKeySet, ami: int, persons: int, value: str) -> Observation:
    return Observation(
        geo_type="county",
        geo_code=geo.county,
        metric_code="mtsp_income_limit",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        value=Decimal(value),
        value_text=f"{ami}:{persons}",
        vintage=f"FY2026:{ami}:{persons}",
        retrieval_url="https://www.huduser.gov/portal/datasets/mtsp/mtsp26/MTSP-IncAvg-Data-FY26.xlsx",
    )


@pytest.mark.asyncio
async def test_derived_not_written_when_inputs_missing(sulphur_geo: GeoKeySet) -> None:
    rows = [obs async for obs in compute_derived(sulphur_geo, [])]
    assert rows == []


@pytest.mark.asyncio
async def test_construction_share_lq_and_hhi(sulphur_geo: GeoKeySet) -> None:
    store = [
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="qcew_emp_total",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("50000"),
            vintage="2025Q4",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/22019.csv",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="qcew_emp_private_total",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("40000"),
            vintage="2025Q4",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/22019.csv",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="qcew_emp_23",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("4000"),
            vintage="2025Q4",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/22019.csv",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="qcew_emp_by_naics",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("4000"),
            value_text="23",
            vintage="2025Q4:23",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/22019.csv",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="qcew_emp_by_naics",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("36000"),
            value_text="62",
            vintage="2025Q4:62",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/22019.csv",
        ),
        Observation(
            geo_type="nation",
            geo_code="US000",
            metric_code="qcew_emp_us_total",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("1000000"),
            vintage="2025Q4",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/US000.csv",
        ),
        Observation(
            geo_type="nation",
            geo_code="US000",
            metric_code="qcew_emp_us_23",
            period_start=date(2025, 10, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("80000"),
            vintage="2025Q4",
            retrieval_url="https://data.bls.gov/cew/data/api/2025/4/area/US000.csv",
        ),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    share = next(obs for obs in rows if obs.metric_code == "emp_construction_share")
    permanent = next(obs for obs in rows if obs.metric_code == "emp_permanent_base")
    lq = next(obs for obs in rows if obs.metric_code == "emp_lq_23")
    hhi = next(obs for obs in rows if obs.metric_code == "emp_hhi")
    assert share.value == Decimal("0.08")
    assert permanent.value == Decimal("46000")
    assert lq.value == Decimal("1.25")
    assert hhi.value == Decimal("8200")
    store = [
        _acs(sulphur_geo, "acs_occupied_units", "1000"),
        _acs(sulphur_geo, "acs_renter_occupied", "400"),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    share = next(obs for obs in rows if obs.metric_code == "renter_share")
    assert share.value == Decimal("0.4")
    assert share.retrieval_url.startswith("https://deal-engine.invalid/features/")


@pytest.mark.asyncio
async def test_lihtc_units_copied_from_source_metric(sulphur_geo: GeoKeySet) -> None:
    store = [
        Observation(
            geo_type="block",
            geo_code=sulphur_geo.block or sulphur_geo.county,
            metric_code="lihtc_units_3mi",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("80"),
            value_text='{"yr_pis": {"2018": 1}}',
            vintage="lihtcpub",
            retrieval_url="https://www.huduser.gov/portal/datasets/lihtc/LIHTCPUB.zip",
        )
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    copied = next(obs for obs in rows if obs.metric_code == "lihtc_units_within_3mi")
    assert copied.value == Decimal("80")
    assert copied.retrieval_url.startswith("https://deal-engine.invalid/features/")


@pytest.mark.asyncio
async def test_lihtc_units_per_100_renter_units_at_matching_ring(sulphur_geo: GeoKeySet) -> None:
    store = [
        Observation(
            geo_type="ring",
            geo_code="3mi",
            geo_name="3-mile ring",
            metric_code="lihtc_units",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("80"),
            vintage="lihtcpub",
            retrieval_url="https://www.huduser.gov/portal/datasets/lihtc/LIHTCPUB.zip",
            subject_address=sulphur_geo.address,
        ),
        _acs(sulphur_geo, "acs_renter_occupied", "400"),
        _acs(sulphur_geo, "acs_renter_occupied", "50", geo_type="ring", geo_code="3mi"),
        _acs(sulphur_geo, "acs_renter_occupied", "20", geo_type="ring", geo_code="1mi"),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    per100 = next(
        obs
        for obs in rows
        if obs.metric_code == "lihtc_units_per_100_renter_units" and obs.geo_code == "3mi"
    )
    assert per100.value == Decimal("160")
    assert per100.geo_type == "ring"
    mixed = [
        obs
        for obs in rows
        if obs.metric_code == "lihtc_units_per_100_renter_units" and obs.geo_code == "1mi"
    ]
    assert mixed == []


@pytest.mark.asyncio
async def test_lodes_rac_hhi_and_job_ratio(sulphur_geo: GeoKeySet) -> None:
    store = [
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="lodes_jobs_at_work",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("40"),
            vintage="2023",
            retrieval_url="https://lehd.ces.census.gov/data/lodes/LODES8/la/wac/la_wac_S000_JT00_2023.csv.gz",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="lodes_jobs_at_home",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("20"),
            vintage="2023",
            retrieval_url="https://lehd.ces.census.gov/data/lodes/LODES8/la/rac/la_rac_S000_JT00_2023.csv.gz",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="lodes_residents_by_naics",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("8"),
            value_text="23",
            vintage="2023:23",
            retrieval_url="https://lehd.ces.census.gov/data/lodes/LODES8/la/rac/la_rac_S000_JT00_2023.csv.gz",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="lodes_residents_by_naics",
            period_start=date(2023, 1, 1),
            period_end=date(2023, 12, 31),
            value=Decimal("12"),
            value_text="44-45",
            vintage="2023:44-45",
            retrieval_url="https://lehd.ces.census.gov/data/lodes/LODES8/la/rac/la_rac_S000_JT00_2023.csv.gz",
        ),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    ratio = next(obs for obs in rows if obs.metric_code == "inflow_outflow_job_ratio")
    hhi = next(obs for obs in rows if obs.metric_code == "emp_sector_hhi_rac")
    assert ratio.value == Decimal("2")
    assert hhi.value == Decimal("5200")


@pytest.mark.asyncio
async def test_lihtc_max_rent_from_published_mtsp(sulphur_geo: GeoKeySet) -> None:
    store = [
        _mtsp(sulphur_geo, 50, 1, "32550"),
        _mtsp(sulphur_geo, 50, 2, "37200"),
        _mtsp(sulphur_geo, 60, 3, "50220"),
        _mtsp(sulphur_geo, 60, 4, "55800"),
        _mtsp(sulphur_geo, 80, 3, "66960"),
        _mtsp(sulphur_geo, 80, 6, "86320"),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]
    by_code = {obs.metric_code: obs.value for obs in rows}
    assert by_code["lihtc_max_rent_0br_50"] == Decimal("813.75")
    assert by_code["lihtc_max_rent_1br_50"] == Decimal("871.875")
    assert by_code["lihtc_max_rent_2br_60"] == Decimal("1255.5")
    assert by_code["lihtc_max_rent_2br_80"] == Decimal("1674")
    assert by_code["lihtc_max_rent_4br_80"] == Decimal("2158")


@pytest.mark.asyncio
async def test_affordability_and_supply_at_county_tract_and_ring(sulphur_geo: GeoKeySet) -> None:
    store = [
        _acs(sulphur_geo, "acs_median_hh_income_renter", "38697"),
        _acs(sulphur_geo, "acs_median_gross_rent", "900"),
        _acs(sulphur_geo, "acs_renter_occupied", "400"),
        _acs(sulphur_geo, "acs_median_hh_income_renter", "36000", geo_type="tract", geo_code="22019003300"),
        _acs(sulphur_geo, "acs_median_gross_rent", "850", geo_type="tract", geo_code="22019003300"),
        _acs(sulphur_geo, "acs_renter_occupied", "80", geo_type="tract", geo_code="22019003300"),
        _acs(sulphur_geo, "acs_median_hh_income_renter", "35000", geo_type="ring", geo_code="1mi"),
        _acs(sulphur_geo, "acs_median_gross_rent", "800", geo_type="ring", geo_code="1mi"),
        _acs(sulphur_geo, "acs_renter_occupied", "50", geo_type="ring", geo_code="1mi"),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="il_median_family",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 12, 31),
            value=Decimal("93000"),
            vintage="FY2026",
            retrieval_url="https://www.huduser.gov/portal/datasets/il/il26/Section8-FY26.xlsx",
        ),
        Observation(
            geo_type="county",
            geo_code=sulphur_geo.county,
            metric_code="bps_mf_units_t36m",
            period_start=date(2023, 1, 1),
            period_end=date(2025, 12, 31),
            value=Decimal("1008"),
            vintage="2023-2025",
            retrieval_url="https://www2.census.gov/econ/bps/County/co2025a.txt",
        ),
        _mtsp(sulphur_geo, 60, 3, "50220"),
    ]
    rows = [obs async for obs in compute_derived(sulphur_geo, store)]

    def at(code: str, geo_type: str, geo_code: str) -> Observation:
        return next(
            obs
            for obs in rows
            if obs.metric_code == code and obs.geo_type == geo_type and obs.geo_code == geo_code
        )

    county_afford = at("affordable_rent_30pct_renter_median", "county", sulphur_geo.county)
    assert county_afford.value == Decimal("38697") * Decimal("0.30") / Decimal("12")
    county_gap = at("rent_to_income_gap", "county", sulphur_geo.county)
    assert county_gap.value == Decimal("900") - county_afford.value
    ring_headroom = at("rent_ceiling_headroom", "ring", "1mi")
    assert ring_headroom.value == Decimal("1255.5") - Decimal("800")
    tract_ami = at("renter_income_as_pct_ami", "tract", "22019003300")
    assert tract_ami.value == Decimal("36000") / Decimal("93000")
    supply_county = at("supply_pct_renter_stock_t36m", "county", sulphur_geo.county)
    assert supply_county.value == Decimal("1008") / Decimal("400")
    supply_rings = [
        obs
        for obs in rows
        if obs.metric_code == "supply_pct_renter_stock_t36m" and obs.geo_type != "county"
    ]
    assert supply_rings == []
