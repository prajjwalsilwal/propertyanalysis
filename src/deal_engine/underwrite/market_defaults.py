"""Market-layer numbers become ESTIMATED defaults and checks — never silent VERIFIED."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from deal_engine.underwrite.model import Deal
from deal_engine.underwrite.policy import load_thresholds
from deal_engine.underwrite.provenance import InputStatus, estimated


def _d(value: object) -> Decimal:
    return Decimal(str(value))


def _row(factor: str, rating: float, evidence: str, metric: str, value: object) -> dict[str, Any]:
    return {
        "factor": factor,
        "rating": rating,
        "weighted": rating,
        "evidence": f"{metric}={value}; {evidence}",
        "source": "MARKET_DATA",
        "status": InputStatus.ESTIMATED.value,
    }


def apply_market_defaults(
    deal: Deal, metrics: dict[str, Any]
) -> tuple[Deal, list[str]]:
    policy = load_thresholds()
    warn_pct = Decimal(str(policy["acquisition"]["rent_vs_median_warn_pct"]))
    floor = Decimal(str(policy["acquisition"].get("insurance_parish_floor_per_unit", 2500)))
    warnings: list[str] = []
    rows: list[dict[str, Any]] = [
        r for r in deal.scorecard if r.get("source") != "MARKET_DATA"
    ]
    updates: dict[str, Any] = {}
    freddie = metrics.get("fred_freddie_mf_rate")
    dgs10 = metrics.get("fred_dgs10")
    sofr = metrics.get("fred_sofr")
    as_of = date.today()
    if freddie is not None and deal.interest_rate.status is InputStatus.ASSUMED:
        updates["interest_rate"] = estimated(
            _d(freddie),
            source="FRED:OBMMIC30YF",
            as_of=as_of,
            entered_by="fred",
        )
        rows.append(
            _row(
                "agency_debt_rate",
                3.0,
                "Freddie Mac multifamily rate from FRED",
                "fred_freddie_mf_rate",
                freddie,
            )
        )
    dscr_floor = Decimal(str(policy["acquisition"]["min_dscr"]))
    rows.append(
        _row(
            "dscr_min_policy",
            3.0,
            "policy min DSCR (sourced Raw cell; FRED debt rate when present)",
            "dscr_min",
            dscr_floor,
        )
    )
    if dgs10 is not None:
        rows.append(_row("treasury_10y", 3.0, "FRED DGS10", "fred_dgs10", dgs10))
    if sofr is not None:
        rows.append(_row("sofr", 3.0, "FRED SOFR", "fred_sofr", sofr))
    cpi = metrics.get("fred_cpi_south")
    if cpi is not None:
        rows.append(
            _row("regional_cpi", 3.0, "South CPI for insurance/utilities context", "fred_cpi_south", cpi)
        )
    # Entry / exit cap Raw cells: entry from NOI/price is derived elsewhere; exit default
    # spread is recorded when FRED debt exists so EXIT_CAP_RED can cite the series.
    if freddie is not None or dgs10 is not None:
        spread_bps = policy["acquisition"]["default_exit_cap_spread_bps"]
        rows.append(
            _row(
                "exit_cap_spread",
                3.0,
                f"+{spread_bps}bps over entry; debt context FRED",
                "fred_freddie_mf_rate" if freddie is not None else "fred_dgs10",
                freddie if freddie is not None else dgs10,
            )
        )
    rent = metrics.get("proforma_rent_2br")
    median = metrics.get("acs_median_gross_rent")
    lihtc = metrics.get("lihtc_max_rent_2br_60")
    afford = metrics.get("affordable_rent_30pct_renter_median")
    if rent is not None and median is not None and _d(median) > 0:
        if _d(rent) > _d(median) * (Decimal("1") + warn_pct):
            warnings.append(
                f"RENT_VS_MEDIAN: proforma {_d(rent)} exceeds ring median {_d(median)} by >{warn_pct}"
            )
        rows.append(
            _row(
                "achievable_rent",
                3.0 if _d(rent) <= _d(median) * (Decimal("1") + warn_pct) else 2.0,
                "ring median vs proforma",
                "acs_median_gross_rent",
                median,
            )
        )
    if rent is not None and afford is not None and _d(rent) > _d(afford):
        warnings.append(
            "RENT_GROWTH_CAPPED: proforma rent exceeds 30% of renter median income; cap at wage growth"
        )
    if lihtc is not None:
        rows.append(
            _row("lihtc_ceiling", 3.0, "LIHTC 60% AMI 2BR ceiling", "lihtc_max_rent_2br_60", lihtc)
        )
    bps = metrics.get("bps_mf_units")
    if bps is not None:
        rows.append(_row("supply_pipeline", 2.0, "BPS multifamily units", "bps_mf_units", bps))
    lihtc_share = metrics.get("lihtc_units_per_100_renter_units")
    if lihtc_share is not None:
        rows.append(
            _row(
                "lihtc_concentration",
                3.0,
                "LIHTC units per 100 renter units",
                "lihtc_units_per_100_renter_units",
                lihtc_share,
            )
        )
    if metrics.get("flood_zone") or metrics.get("nri_score") is not None:
        rows.append(
            _row(
                "insurance_sanity",
                2.0,
                f"flood_zone={metrics.get('flood_zone')} sfha={metrics.get('flood_sfha')}",
                "nri_score",
                metrics.get("nri_score"),
            )
        )
    insurance = next(line for line in deal.opex_line_items if line.code == "insurance")
    per_unit = _d(insurance.current.value) / _d(deal.units.value)
    if per_unit < floor:
        warnings.append(f"INSURANCE_FLOOR: {per_unit}/unit below parish floor {floor}")
    hhi = metrics.get("emp_hhi")
    if hhi is not None:
        rating = 2.0 if _d(hhi) > Decimal("0.15") else 4.0
        rows.append(
            _row(
                "industry_durability",
                rating,
                f"construction share {metrics.get('emp_construction_share')}; LQ23 {metrics.get('emp_lq_23')}",
                "emp_hhi",
                hhi,
            )
        )
    pop = metrics.get("pep_population_cagr")
    if pop is not None:
        rating = 2.0 if _d(pop) < 0 else 4.0
        rows.append(
            _row(
                "population_growth",
                rating,
                f"net_migration_returns={metrics.get('net_migration_returns')}",
                "pep_population_cagr",
                pop,
            )
        )
    updates["scorecard"] = rows
    updated = deal.model_copy(update=updates)
    return updated, warnings
