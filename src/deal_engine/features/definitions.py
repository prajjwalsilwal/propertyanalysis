"""Derived metric catalog. Formulas are in module docstrings, readable by a non-engineer."""

from __future__ import annotations

from deal_engine.types import MetricDef, SourceDef

DERIVED_SOURCE = SourceDef(
    code="derived",
    name="Engine-derived features",
    tier="C",
    base_url="https://deal-engine.invalid/features",
    cadence="on_ingest",
    typical_lag_days=0,
)


def _m(code: str, name: str, unit: str, description: str) -> MetricDef:
    return MetricDef(code=code, name=name, unit=unit, description=description, is_derived=True)


# pop_cagr_5y
"""
Compound annual population growth over five years.

Take the county population at the end of the latest year (P_end) and the
population five years earlier (P_start). CAGR = (P_end / P_start) ** (1/5) - 1.

If either population is missing, this metric is not written.
"""

# pop_cagr_10y
"""
Same as pop_cagr_5y with a ten-year span: (P_end / P_start) ** (1/10) - 1.
"""

# hh_formation_rate
"""
Annualized household formation: (households_end / households_start) ** (1/n) - 1
where n is the number of years between the two ACS vintages used.
"""

# emp_lq_{naics}
"""
Location quotient for a NAICS sector: (local sector employment / local total
employment) divided by (national sector employment / national total employment).
A value of 1.0 means the county matches the national mix. Missing local or
national employment for that NAICS means the LQ is not written.
"""

# emp_hhi
"""
Herfindahl-Hirschman index across 2-digit NAICS employment shares in the county.
HHI = sum(share_i^2) * 10000 on a 0-10000 scale. Requires a complete 2-digit
employment distribution; if any required share is missing, not written.
"""

# emp_construction_share
"""
NAICS 23 (construction) employment divided by total county employment.
"""

# emp_permanent_base
"""
Total county employment minus NAICS 23. Isolates the non-construction base.
"""

# supply_demand_ratio
"""
Multifamily units permitted over the trailing 36 months divided by household
growth over the same 36 months. If household growth is zero or missing, not written.
"""

# rent_burden_gt30
"""
Share of renter households paying 30% or more of income in gross rent
(ACS B25070 cells 007 through 010 over the computed universe).
"""

# rent_burden_gt50
"""
Share of renter households paying 50% or more of income in gross rent
(ACS B25070 cell 010 over the computed universe).
"""

# renter_share
"""
Renter-occupied units divided by occupied housing units (ACS B25003).
"""

# vacancy_usps
"""
USPS vacancy rate from HUD Aggregated USPS Administrative Data, if that adapter
wrote observations. Not estimated from ACS.
"""

# lihtc_units_within_3mi
"""
Count of LIHTC units in properties whose point location is within 3 miles of
the subject. A companion distribution of placed-in-service years is written as
value_text JSON when the count is written.
"""

# lihtc_max_rent_{br}br_{ami}
"""
LIHTC maximum gross rent by bedroom count and AMI set-aside.

Source of truth is HUD's published MTSP income-averaging workbook (50/60/80%
limits by household size), not Section 8 income limits. Imputed household size
is 1.5 x bedrooms (a studio is 1 person). Half-person sizes interpolate the
adjacent published person limits. Max gross rent = 0.30 x applicable limit / 12.
The Section 42 4-person size-adjustment formula is a cross-check; hold-harmless
can make Section 8 limits diverge from MTSP.
"""

# affordable_rent_30pct_renter_median
"""
Monthly rent a median renter household can pay at 30% of income:
acs_median_hh_income_renter x 0.30 / 12. Written at county, tract, and ring.
"""

# rent_to_income_gap
"""
acs_median_gross_rent minus affordable_rent_30pct_renter_median. Positive means
the typical unit costs more than 30% of typical renter income.
"""

# rent_ceiling_headroom
"""
lihtc_max_rent_2br_60 minus acs_median_gross_rent. Positive means area 60% 2BR
LIHTC max rent sits above local median gross rent.
"""

# renter_income_as_pct_ami
"""
acs_median_hh_income_renter / HUD median family income (il_median_family).
AMI is the area (county/HMFA) figure applied at tract and ring as well.
"""

# supply_pct_renter_stock_t36m
"""
bps_mf_units_t36m / acs_renter_occupied at the *same* geography. BPS county
files have no tract or ring analog, so this metric is county-only. A ring
denominator with a county numerator is not written.
"""

# emp_sector_hhi_rac
"""
Herfindahl-Hirschman index of LODES RAC (residence-area) NAICS sector shares.
HHI = sum(share_i^2) * 10000. Measures how concentrated resident employment is.
"""

# inflow_outflow_job_ratio
"""
LODES WAC C000 (jobs located in the county) divided by RAC C000 (jobs held by
county residents). Above 1.0 means the county is a net importer of workers.
"""

# lihtc_units_per_100_renter_units
"""
LIHTC units in the same ring divided by ACS renter-occupied units in that ring,
times 100. Numerator and denominator must share a ring; a 3-mile property count
is not divided by a 1-mile renter stock.
"""

# Derived metrics that must exist at every (geo_type, geo_code) where ALL listed
# inputs have a non-null value. Area-wide companions (AMI, MTSP) are omitted so
# they neither expand nor shrink the required geo set.
DERIVED_SAME_GEO_INPUTS: dict[str, tuple[str, ...]] = {
    "renter_share": ("acs_occupied_units", "acs_renter_occupied"),
    "rent_burden_gt30": (
        "acs_rent_burden_universe",
        "acs_rent_burden_not_computed",
        "acs_rent_burden_30_34",
        "acs_rent_burden_35_39",
        "acs_rent_burden_40_49",
        "acs_rent_burden_50_plus",
    ),
    "rent_burden_gt50": (
        "acs_rent_burden_universe",
        "acs_rent_burden_not_computed",
        "acs_rent_burden_50_plus",
    ),
    "affordable_rent_30pct_renter_median": ("acs_median_hh_income_renter",),
    "rent_to_income_gap": ("acs_median_hh_income_renter", "acs_median_gross_rent"),
    "rent_ceiling_headroom": ("acs_median_gross_rent",),
    "renter_income_as_pct_ami": ("acs_median_hh_income_renter",),
    "supply_pct_renter_stock_t36m": ("bps_mf_units_t36m", "acs_renter_occupied"),
    "lihtc_units_per_100_renter_units": ("lihtc_units", "acs_renter_occupied"),
    "pct_renter_stock_subsidized": ("subsidized_units", "acs_renter_occupied"),
    "emp_sector_hhi_rac": ("lodes_residents_by_naics", "lodes_jobs_at_home"),
    "inflow_outflow_job_ratio": ("lodes_jobs_at_work", "lodes_jobs_at_home"),
}

# Additional metrics that must exist somewhere (not necessarily at the same geo)
# before the derived row is required at the same-geo intersection.
DERIVED_REQUIRES_ANYWHERE: dict[str, tuple[str, ...]] = {
    "rent_ceiling_headroom": ("lihtc_max_rent_2br_60",),
    "renter_income_as_pct_ami": ("il_median_family",),
}

# Same-geo inputs that must be strictly positive before the derived row is
# required. Matches compute: never treat a zero denominator as a missing output.
DERIVED_POSITIVE_INPUTS: dict[str, tuple[str, ...]] = {
    "renter_share": ("acs_occupied_units",),
    "supply_pct_renter_stock_t36m": ("acs_renter_occupied",),
    "lihtc_units_per_100_renter_units": ("acs_renter_occupied",),
    "pct_renter_stock_subsidized": ("acs_renter_occupied",),
    "emp_sector_hhi_rac": ("lodes_jobs_at_home",),
    "inflow_outflow_job_ratio": ("lodes_jobs_at_home",),
}

# Same-geo (minuend, subtrahend) pairs; derived is required only when difference > 0.
DERIVED_POSITIVE_DIFF: dict[str, tuple[tuple[str, str], ...]] = {
    "rent_burden_gt30": (("acs_rent_burden_universe", "acs_rent_burden_not_computed"),),
    "rent_burden_gt50": (("acs_rent_burden_universe", "acs_rent_burden_not_computed"),),
}

DERIVED_METRICS: list[MetricDef] = [
    _m("pop_cagr_5y", "Population CAGR (5 year)", "ratio", "Compound annual population growth, 5-year window."),
    _m("pop_cagr_10y", "Population CAGR (10 year)", "ratio", "Compound annual population growth, 10-year window."),
    _m("hh_formation_rate", "Household formation rate", "ratio", "Annualized growth in households."),
    _m("emp_lq_23", "Location quotient NAICS 23", "ratio", "Construction employment location quotient."),
    _m("emp_hhi", "Employment HHI (2-digit NAICS)", "index", "Herfindahl index of 2-digit NAICS employment shares."),
    _m("emp_construction_share", "Construction employment share", "ratio", "NAICS 23 employment / total employment."),
    _m("emp_permanent_base", "Permanent employment base", "jobs", "Total employment minus NAICS 23."),
    _m(
        "supply_demand_ratio",
        "MF permit / household growth (T36M)",
        "ratio",
        "Multifamily units permitted trailing 36 months over household growth trailing 36 months.",
    ),
    _m(
        "supply_pct_renter_stock_t36m",
        "MF permits T36M / renter-occupied stock",
        "ratio",
        "Trailing-36-month county multifamily units permitted divided by ACS "
        "renter-occupied units at the same geography. Census BPS county files "
        "are county-only by construction; this ratio is not written at tract "
        "or ring because that would mix a county numerator with a smaller "
        "denominator.",
    ),
    _m("rent_burden_gt30", "Rent burden >= 30%", "ratio", "Share of renters paying 30%+ of income in rent."),
    _m("rent_burden_gt50", "Rent burden >= 50%", "ratio", "Share of renters paying 50%+ of income in rent."),
    _m("renter_share", "Renter share of occupied units", "ratio", "Renter-occupied / occupied housing units."),
    _m("vacancy_usps", "USPS vacancy rate", "ratio", "HUD USPS administrative vacancy rate."),
    _m(
        "lihtc_units_within_3mi",
        "LIHTC units within 3 miles",
        "units",
        "LIHTC units whose property point is within 3 miles of the subject.",
    ),
    _m(
        "affordable_rent_30pct_renter_median",
        "Affordable rent at 30% of renter median income",
        "usd",
        "Monthly 30% of ACS median renter household income.",
    ),
    _m(
        "rent_to_income_gap",
        "Median rent minus 30% of renter median income",
        "usd",
        "ACS median gross rent minus affordable rent at 30% of renter median income.",
    ),
    _m(
        "rent_ceiling_headroom",
        "LIHTC 2BR 60% max rent minus median gross rent",
        "usd",
        "Area 60% AMI 2BR LIHTC max gross rent minus ACS median gross rent.",
    ),
    _m(
        "renter_income_as_pct_ami",
        "Renter median income as % of AMI",
        "ratio",
        "ACS median renter household income divided by HUD median family income.",
    ),
    _m(
        "emp_sector_hhi_rac",
        "Resident-job HHI (LODES RAC NAICS)",
        "index",
        "Herfindahl index of LODES residence-area NAICS sector shares.",
    ),
    _m(
        "inflow_outflow_job_ratio",
        "Workplace jobs / resident jobs",
        "ratio",
        "LODES WAC C000 divided by RAC C000.",
    ),
    _m(
        "lihtc_units_per_100_renter_units",
        "LIHTC units per 100 renter-occupied units",
        "ratio",
        "Ring LIHTC units divided by ring ACS renter-occupied units, times 100.",
    ),
    _m(
        "pct_renter_stock_subsidized",
        "HUD-assisted units as share of renter stock",
        "ratio",
        "HUD Picture subsidized units divided by ACS renter-occupied units at the same geography.",
    ),
    _m(
        "emp_hhi_peer_75th",
        "Peer-county employment HHI 75th percentile",
        "index",
        "75th-percentile employment HHI among peer counties (claimed; may not compute yet).",
    ),
    _m(
        "regional_replacement_cost_per_unit",
        "Regional replacement cost per unit",
        "usd",
        "Regional replacement cost per multifamily unit (claimed; may not compute yet).",
    ),
]

for _br in (0, 1, 2, 3, 4):
    for _ami in (50, 60, 80):
        DERIVED_METRICS.append(
            _m(
                f"lihtc_max_rent_{_br}br_{_ami}",
                f"LIHTC max gross rent {_br}BR {_ami}% AMI",
                "usd",
                "Section 42 max gross rent from published MTSP income limits.",
            )
        )
