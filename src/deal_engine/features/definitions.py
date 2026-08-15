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
]
