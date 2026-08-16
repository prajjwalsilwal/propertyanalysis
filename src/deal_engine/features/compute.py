"""Compute derived metrics. Missing inputs => skip the metric, log the gap. Never write zero as a stand-in."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal

import structlog

from deal_engine.constants import LIHTC_AMI_PERCENTS, LIHTC_BEDROOMS, PER_HUNDRED
from deal_engine.features.definitions import DERIVED_METRICS, DERIVED_SOURCE
from deal_engine.features.lihtc_rent import (
    MONTHS_PER_YEAR,
    RENT_SHARE_OF_INCOME,
    imputed_persons,
    interpolate_income_limit,
    max_gross_rent,
)
from deal_engine.readout.stats import moe_of_ratio, moe_of_sum
from deal_engine.types import GeoKeySet, Observation

log = structlog.get_logger(__name__)

HHI_SCALE = Decimal("10000")
CAGR_5_YEARS = 5
CAGR_10_YEARS = 10
ACS_GEO_TYPES = frozenset({"county", "tract", "ring"})


class DerivedGap:
    def __init__(self, metric_code: str, reason: str) -> None:
        self.metric_code = metric_code
        self.reason = reason


def formula_url(metric_code: str) -> str:
    return f"{DERIVED_SOURCE.base_url}/{metric_code}"


def _latest(rows: Sequence[Observation]) -> Observation | None:
    if not rows:
        return None
    return max(rows, key=lambda r: (r.period_end, r.period_start))


def _latest_at(
    rows: Sequence[Observation],
    geo_type: str,
    geo_code: str,
) -> Observation | None:
    return _latest([row for row in rows if row.geo_type == geo_type and row.geo_code == geo_code])


def _acs_geos(store: Sequence[Observation]) -> list[tuple[str, str, str | None]]:
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str, str | None]] = []
    for obs in store:
        if obs.geo_type not in ACS_GEO_TYPES:
            continue
        key = (obs.geo_type, obs.geo_code)
        if key in seen:
            continue
        seen.add(key)
        out.append((obs.geo_type, obs.geo_code, obs.geo_name))
    return out


def _cagr(start: Decimal, end: Decimal, years: int) -> Decimal | None:
    if start <= 0 or years <= 0:
        return None
    return (end / start) ** (Decimal(1) / Decimal(years)) - Decimal(1)


def _obs(
    geo: GeoKeySet,
    metric_code: str,
    value: Decimal,
    period_start: date,
    period_end: date,
    vintage: str,
    *,
    geo_type: str = "county",
    geo_code: str | None = None,
    geo_name: str | None = None,
    moe: Decimal | None = None,
) -> Observation:
    code = geo_code or geo.county
    name = geo_name
    if name is None and geo_type == "county":
        name = geo.names.get("county")
    return Observation(
        geo_type=geo_type,
        geo_code=code,
        geo_name=name,
        metric_code=metric_code,
        period_start=period_start,
        period_end=period_end,
        value=value,
        moe=moe,
        vintage=vintage,
        retrieval_url=formula_url(metric_code),
        subject_address=geo.address if geo_type == "ring" else None,
    )


def _parse_mtsp_key(value_text: str | None) -> tuple[int, int] | None:
    if not value_text or ":" not in value_text:
        return None
    ami_raw, persons_raw = value_text.split(":", 1)
    try:
        return int(ami_raw), int(persons_raw)
    except ValueError:
        return None


async def compute_derived(
    geo: GeoKeySet,
    store: Sequence[Observation],
) -> AsyncIterator[Observation]:
    by_code: dict[str, list[Observation]] = {}
    for obs in store:
        by_code.setdefault(obs.metric_code, []).append(obs)

    declared = {m.code for m in DERIVED_METRICS}
    _ = declared

    geos = _acs_geos(store)

    for geo_type, geo_code, geo_name in geos:
        occ = _latest_at(by_code.get("acs_occupied_units", []), geo_type, geo_code)
        renter = _latest_at(by_code.get("acs_renter_occupied", []), geo_type, geo_code)
        if (
            occ is not None
            and renter is not None
            and occ.value is not None
            and renter.value is not None
            and occ.value > 0
        ):
            yield _obs(
                geo,
                "renter_share",
                renter.value / occ.value,
                occ.period_start,
                occ.period_end,
                f"derived:{occ.vintage}",
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
            )

        universe = _latest_at(by_code.get("acs_rent_burden_universe", []), geo_type, geo_code)
        not_computed = _latest_at(by_code.get("acs_rent_burden_not_computed", []), geo_type, geo_code)
        b30 = _latest_at(by_code.get("acs_rent_burden_30_34", []), geo_type, geo_code)
        b35 = _latest_at(by_code.get("acs_rent_burden_35_39", []), geo_type, geo_code)
        b40 = _latest_at(by_code.get("acs_rent_burden_40_49", []), geo_type, geo_code)
        b50 = _latest_at(by_code.get("acs_rent_burden_50_plus", []), geo_type, geo_code)
        if (
            universe is not None
            and not_computed is not None
            and b30 is not None
            and b35 is not None
            and b40 is not None
            and b50 is not None
            and universe.value is not None
            and not_computed.value is not None
            and b30.value is not None
            and b35.value is not None
            and b40.value is not None
            and b50.value is not None
        ):
            denom = universe.value - not_computed.value
            if denom > 0:
                numer = b30.value + b35.value + b40.value + b50.value
                gt30 = numer / denom
                moe_numer = moe_of_sum([b30.moe, b35.moe, b40.moe, b50.moe])
                moe_denom = moe_of_sum([universe.moe, not_computed.moe])
                moe_gt30 = moe_of_ratio(numer, moe_numer, denom, moe_denom)
                moe_gt50 = moe_of_ratio(b50.value, b50.moe, denom, moe_denom)
                yield _obs(
                    geo,
                    "rent_burden_gt30",
                    gt30,
                    universe.period_start,
                    universe.period_end,
                    f"derived:{universe.vintage}",
                    geo_type=geo_type,
                    geo_code=geo_code,
                    geo_name=geo_name,
                    moe=moe_gt30,
                )
                yield _obs(
                    geo,
                    "rent_burden_gt50",
                    b50.value / denom,
                    universe.period_start,
                    universe.period_end,
                    f"derived:{universe.vintage}",
                    geo_type=geo_type,
                    geo_code=geo_code,
                    geo_name=geo_name,
                    moe=moe_gt50,
                )

    if not any(obs.metric_code == "renter_share" for obs in store):
        if not any(
            _latest_at(by_code.get("acs_occupied_units", []), gtype, gcode) is not None
            and _latest_at(by_code.get("acs_renter_occupied", []), gtype, gcode) is not None
            for gtype, gcode, _name in geos
        ):
            log.info(
                "derived_gap",
                metric="renter_share",
                reason="missing acs_occupied_units or acs_renter_occupied",
            )

    total = _latest(by_code.get("qcew_emp_total", []))
    construction = _latest(by_code.get("qcew_emp_23", []))
    if (
        total is not None
        and construction is not None
        and total.value is not None
        and construction.value is not None
        and total.value > 0
    ):
        yield _obs(
            geo,
            "emp_construction_share",
            construction.value / total.value,
            total.period_start,
            total.period_end,
            f"derived:{total.vintage}",
        )
        yield _obs(
            geo,
            "emp_permanent_base",
            total.value - construction.value,
            total.period_start,
            total.period_end,
            f"derived:{total.vintage}",
        )
    else:
        log.info("derived_gap", metric="emp_construction_share", reason="missing qcew_emp_total or qcew_emp_23")

    private_total = _latest(by_code.get("qcew_emp_private_total", []))
    us_total = _latest(by_code.get("qcew_emp_us_total", []))
    us_23 = _latest(by_code.get("qcew_emp_us_23", []))
    if (
        construction is not None
        and private_total is not None
        and us_23 is not None
        and us_total is not None
        and construction.value is not None
        and private_total.value is not None
        and us_23.value is not None
        and us_total.value is not None
        and private_total.value > 0
        and us_total.value > 0
    ):
        local_share = construction.value / private_total.value
        national_share = us_23.value / us_total.value
        if national_share > 0:
            yield _obs(
                geo,
                "emp_lq_23",
                local_share / national_share,
                private_total.period_start,
                private_total.period_end,
                f"derived:{private_total.vintage}",
            )
        else:
            log.info("derived_gap", metric="emp_lq_23", reason="national NAICS 23 share is zero")
    else:
        log.info("derived_gap", metric="emp_lq_23", reason="missing local/US QCEW private totals for LQ")

    naics_rows = [
        obs
        for obs in by_code.get("qcew_emp_by_naics", [])
        if obs.geo_type == "county" and obs.value is not None and obs.value_text
    ]
    if naics_rows and private_total is not None and private_total.value and private_total.value > 0:
        vintage = private_total.vintage
        same = [obs for obs in naics_rows if obs.vintage.startswith(vintage)]
        use = same or naics_rows
        shares_sq = Decimal("0")
        for obs in use:
            assert obs.value is not None
            share = obs.value / private_total.value
            shares_sq += share * share
        yield _obs(
            geo,
            "emp_hhi",
            shares_sq * HHI_SCALE,
            private_total.period_start,
            private_total.period_end,
            f"derived:{private_total.vintage}",
        )
    else:
        log.info("derived_gap", metric="emp_hhi", reason="missing private 2-digit QCEW distribution")

    pops = sorted(by_code.get("pep_population", []), key=lambda r: r.period_end)
    if len(pops) >= 2:
        end = pops[-1]
        start_5 = next((p for p in reversed(pops[:-1]) if end.period_end.year - p.period_end.year >= CAGR_5_YEARS), None)
        start_10 = next((p for p in reversed(pops[:-1]) if end.period_end.year - p.period_end.year >= CAGR_10_YEARS), None)
        if start_5 is not None and start_5.value and end.value:
            cagr = _cagr(start_5.value, end.value, CAGR_5_YEARS)
            if cagr is not None:
                yield _obs(geo, "pop_cagr_5y", cagr, start_5.period_start, end.period_end, f"derived:{end.vintage}")
        else:
            log.info("derived_gap", metric="pop_cagr_5y", reason="need PEP observations 5 years apart")
        if start_10 is not None and start_10.value and end.value:
            cagr = _cagr(start_10.value, end.value, CAGR_10_YEARS)
            if cagr is not None:
                yield _obs(geo, "pop_cagr_10y", cagr, start_10.period_start, end.period_end, f"derived:{end.vintage}")
        else:
            log.info("derived_gap", metric="pop_cagr_10y", reason="need PEP observations 10 years apart")
    else:
        log.info("derived_gap", metric="pop_cagr_5y", reason="fewer than two pep_population observations")

    lihtc_src = _latest(by_code.get("lihtc_units_3mi", []))
    if lihtc_src is not None and lihtc_src.value is not None:
        yield Observation(
            geo_type="county",
            geo_code=geo.county,
            geo_name=geo.names.get("county"),
            metric_code="lihtc_units_within_3mi",
            period_start=lihtc_src.period_start,
            period_end=lihtc_src.period_end,
            value=lihtc_src.value,
            value_text=lihtc_src.value_text,
            vintage=f"derived:{lihtc_src.vintage}",
            retrieval_url=formula_url("lihtc_units_within_3mi"),
        )
    else:
        log.info("derived_gap", metric="lihtc_units_within_3mi", reason="missing lihtc_units_3mi")

    mtsp_by_ami: dict[int, dict[int, Decimal]] = {}
    mtsp_period: tuple[date, date, str] | None = None
    for obs in by_code.get("mtsp_income_limit", []):
        parsed = _parse_mtsp_key(obs.value_text)
        if parsed is None or obs.value is None:
            continue
        ami, persons = parsed
        mtsp_by_ami.setdefault(ami, {})[persons] = obs.value
        mtsp_period = (obs.period_start, obs.period_end, obs.vintage)
    max_rent_2br_60: Decimal | None = None
    if mtsp_period is not None:
        period_start, period_end, vintage = mtsp_period
        for ami in LIHTC_AMI_PERCENTS:
            by_persons = mtsp_by_ami.get(ami, {})
            for bedrooms in LIHTC_BEDROOMS:
                limit = interpolate_income_limit(by_persons, imputed_persons(bedrooms))
                if limit is None:
                    continue
                rent = max_gross_rent(limit)
                code = f"lihtc_max_rent_{bedrooms}br_{ami}"
                if bedrooms == 2 and ami == 60:
                    max_rent_2br_60 = rent
                yield _obs(
                    geo,
                    code,
                    rent,
                    period_start,
                    period_end,
                    f"derived:{vintage}",
                )
    else:
        log.info("derived_gap", metric="lihtc_max_rent_2br_60", reason="missing mtsp_income_limit")

    ami_obs = _latest(by_code.get("il_median_family", []))
    t36 = _latest(by_code.get("bps_mf_units_t36m", []))
    wrote_afford = False
    wrote_supply = False
    for geo_type, geo_code, geo_name in geos:
        renter_inc = _latest_at(by_code.get("acs_median_hh_income_renter", []), geo_type, geo_code)
        median_rent = _latest_at(by_code.get("acs_median_gross_rent", []), geo_type, geo_code)
        renter_stock = _latest_at(by_code.get("acs_renter_occupied", []), geo_type, geo_code)
        if renter_inc is not None and renter_inc.value is not None:
            affordable = renter_inc.value * RENT_SHARE_OF_INCOME / Decimal(MONTHS_PER_YEAR)
            yield _obs(
                geo,
                "affordable_rent_30pct_renter_median",
                affordable,
                renter_inc.period_start,
                renter_inc.period_end,
                f"derived:{renter_inc.vintage}",
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
            )
            wrote_afford = True
            if median_rent is not None and median_rent.value is not None:
                # affordable = income * 0.30 / 12 → moe scales by same constant
                moe_afford = (
                    None
                    if renter_inc.moe is None
                    else renter_inc.moe * RENT_SHARE_OF_INCOME / Decimal(MONTHS_PER_YEAR)
                )
                gap = median_rent.value - affordable
                gap_moe = None
                if median_rent.moe is not None and moe_afford is not None:
                    gap_moe = moe_of_sum([median_rent.moe, moe_afford])
                yield _obs(
                    geo,
                    "rent_to_income_gap",
                    gap,
                    median_rent.period_start,
                    median_rent.period_end,
                    f"derived:{median_rent.vintage}",
                    geo_type=geo_type,
                    geo_code=geo_code,
                    geo_name=geo_name,
                    moe=gap_moe,
                )
            if ami_obs is not None and ami_obs.value is not None and ami_obs.value > 0:
                yield _obs(
                    geo,
                    "renter_income_as_pct_ami",
                    renter_inc.value / ami_obs.value,
                    renter_inc.period_start,
                    renter_inc.period_end,
                    f"derived:{renter_inc.vintage}",
                    geo_type=geo_type,
                    geo_code=geo_code,
                    geo_name=geo_name,
                )
        if (
            max_rent_2br_60 is not None
            and median_rent is not None
            and median_rent.value is not None
        ):
            yield _obs(
                geo,
                "rent_ceiling_headroom",
                max_rent_2br_60 - median_rent.value,
                median_rent.period_start,
                median_rent.period_end,
                f"derived:{median_rent.vintage}",
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
            )
        if (
            t36 is not None
            and t36.value is not None
            and renter_stock is not None
            and renter_stock.value is not None
            and renter_stock.value > 0
            and geo_type == "county"
        ):
            yield _obs(
                geo,
                "supply_pct_renter_stock_t36m",
                t36.value / renter_stock.value,
                t36.period_start,
                t36.period_end,
                f"derived:{t36.vintage}",
                geo_type=geo_type,
                geo_code=geo_code,
                geo_name=geo_name,
            )
            wrote_supply = True

    if not wrote_afford:
        log.info(
            "derived_gap",
            metric="affordable_rent_30pct_renter_median",
            reason="missing acs_median_hh_income_renter",
        )
    if not wrote_supply:
        log.info(
            "derived_gap",
            metric="supply_pct_renter_stock_t36m",
            reason="missing county bps_mf_units_t36m or acs_renter_occupied; not mixed onto tract/ring",
        )

    for skipped in (
        "hh_formation_rate",
        "supply_demand_ratio",
        "vacancy_usps",
    ):
        log.info("derived_gap", metric=skipped, reason="inputs not present in observation store")

    wrote_lihtc_conc = False
    for geo_type, geo_code, geo_name in geos:
        if geo_type != "ring":
            continue
        ring_units = _latest_at(by_code.get("lihtc_units", []), geo_type, geo_code)
        renter_stock = _latest_at(by_code.get("acs_renter_occupied", []), geo_type, geo_code)
        if (
            ring_units is None
            or ring_units.value is None
            or renter_stock is None
            or renter_stock.value is None
            or renter_stock.value <= 0
        ):
            continue
        yield _obs(
            geo,
            "lihtc_units_per_100_renter_units",
            ring_units.value * Decimal(PER_HUNDRED) / renter_stock.value,
            renter_stock.period_start,
            renter_stock.period_end,
            f"derived:{ring_units.vintage}",
            geo_type=geo_type,
            geo_code=geo_code,
            geo_name=geo_name,
        )
        wrote_lihtc_conc = True
    if not wrote_lihtc_conc:
        log.info(
            "derived_gap",
            metric="lihtc_units_per_100_renter_units",
            reason="missing same-ring lihtc_units and acs_renter_occupied",
        )

    work_jobs = _latest(by_code.get("lodes_jobs_at_work", []))
    home_jobs = _latest(by_code.get("lodes_jobs_at_home", []))
    if (
        work_jobs is not None
        and home_jobs is not None
        and work_jobs.value is not None
        and home_jobs.value is not None
        and home_jobs.value > 0
    ):
        yield _obs(
            geo,
            "inflow_outflow_job_ratio",
            work_jobs.value / home_jobs.value,
            work_jobs.period_start,
            work_jobs.period_end,
            f"derived:{work_jobs.vintage}",
        )
    else:
        log.info(
            "derived_gap",
            metric="inflow_outflow_job_ratio",
            reason="missing lodes_jobs_at_work or lodes_jobs_at_home",
        )

    rac_sectors = [
        obs
        for obs in by_code.get("lodes_residents_by_naics", [])
        if obs.value is not None and obs.geo_type == "county"
    ]
    if rac_sectors and home_jobs is not None and home_jobs.value and home_jobs.value > 0:
        shares_sq = Decimal("0")
        for obs in rac_sectors:
            assert obs.value is not None
            share = obs.value / home_jobs.value
            shares_sq += share * share
        yield _obs(
            geo,
            "emp_sector_hhi_rac",
            shares_sq * HHI_SCALE,
            home_jobs.period_start,
            home_jobs.period_end,
            f"derived:{home_jobs.vintage}",
        )
    else:
        log.info(
            "derived_gap",
            metric="emp_sector_hhi_rac",
            reason="missing LODES RAC sector distribution",
        )

    wrote_sub = False
    for geo_type, geo_code, geo_name in geos:
        sub = _latest_at(by_code.get("subsidized_units", []), geo_type, geo_code)
        renter_stock = _latest_at(by_code.get("acs_renter_occupied", []), geo_type, geo_code)
        if (
            sub is None
            or sub.value is None
            or renter_stock is None
            or renter_stock.value is None
            or renter_stock.value <= 0
        ):
            continue
        yield _obs(
            geo,
            "pct_renter_stock_subsidized",
            sub.value / renter_stock.value,
            renter_stock.period_start,
            renter_stock.period_end,
            f"derived:{sub.vintage}",
            geo_type=geo_type,
            geo_code=geo_code,
            geo_name=geo_name,
        )
        wrote_sub = True
    if not wrote_sub:
        log.info(
            "derived_gap",
            metric="pct_renter_stock_subsidized",
            reason="missing same-geo subsidized_units and acs_renter_occupied",
        )
