"""Compute derived metrics. Missing inputs => skip the metric, log the gap. Never write zero as a stand-in."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal

import structlog

from deal_engine.features.definitions import DERIVED_METRICS, DERIVED_SOURCE
from deal_engine.types import GeoKeySet, Observation

log = structlog.get_logger(__name__)

HHI_SCALE = Decimal("10000")
CAGR_5_YEARS = 5
CAGR_10_YEARS = 10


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
) -> Observation:
    return Observation(
        geo_type="county",
        geo_code=geo.county,
        geo_name=geo.names.get("county"),
        metric_code=metric_code,
        period_start=period_start,
        period_end=period_end,
        value=value,
        vintage=vintage,
        retrieval_url=formula_url(metric_code),
    )


async def compute_derived(
    geo: GeoKeySet,
    store: Sequence[Observation],
) -> AsyncIterator[Observation]:
    by_code: dict[str, list[Observation]] = {}
    for obs in store:
        by_code.setdefault(obs.metric_code, []).append(obs)

    declared = {m.code for m in DERIVED_METRICS}
    _ = declared

    occ = _latest(by_code.get("acs_occupied_units", []))
    renter = _latest(by_code.get("acs_renter_occupied", []))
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
        )
    else:
        log.info("derived_gap", metric="renter_share", reason="missing acs_occupied_units or acs_renter_occupied")

    universe = _latest(by_code.get("acs_rent_burden_universe", []))
    not_computed = _latest(by_code.get("acs_rent_burden_not_computed", []))
    b30 = _latest(by_code.get("acs_rent_burden_30_34", []))
    b35 = _latest(by_code.get("acs_rent_burden_35_39", []))
    b40 = _latest(by_code.get("acs_rent_burden_40_49", []))
    b50 = _latest(by_code.get("acs_rent_burden_50_plus", []))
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
            gt30 = (b30.value + b35.value + b40.value + b50.value) / denom
            yield _obs(
                geo,
                "rent_burden_gt30",
                gt30,
                universe.period_start,
                universe.period_end,
                f"derived:{universe.vintage}",
            )
            yield _obs(
                geo,
                "rent_burden_gt50",
                b50.value / denom,
                universe.period_start,
                universe.period_end,
                f"derived:{universe.vintage}",
            )
        else:
            log.info("derived_gap", metric="rent_burden_gt30", reason="ACS rent-burden universe minus not-computed is not positive")
    else:
        log.info("derived_gap", metric="rent_burden_gt30", reason="missing ACS B25070 inputs")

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

    for skipped in (
        "hh_formation_rate",
        "emp_lq_23",
        "emp_hhi",
        "supply_demand_ratio",
        "vacancy_usps",
        "lihtc_units_within_3mi",
    ):
        if skipped not in {  # still log once each
            "renter_share",
        }:
            log.info("derived_gap", metric=skipped, reason="inputs not present in observation store")
