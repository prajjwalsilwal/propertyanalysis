"""Peppermill fixture: three verified facts; ask is ASSUMED; every other cell is a placeholder."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from deal_engine.underwrite.model import Deal, OpexLine, QuoteStatus
from deal_engine.underwrite.provenance import assumed, subjective, verified

BEGLIS = "2877 S Beglis Pkwy, Sulphur, LA 70665"

VERIFIED = {
    "address": BEGLIS,
    "units": 120,
    "year_built": 2006,
    "purchase_price": Decimal("5000000"),
}

WORKBOOK = {
    "name": "Peppermill",
    "strategy": "ACQUISITION",
    "city": "Sulphur",
    "state": "LA",
    "county": "Calcasieu",
    "driving_miles_from_base": Decimal("203"),
    "current_occupancy": Decimal("0.78"),
    "target_stabilized_occupancy": Decimal("0.93"),
    "property_class": "B-",
    "thesis": "Management / occupancy recovery",
    "target_resident": "Workforce families and young professionals",
    "management_plan": "Self-managed",
    "reno_intensity": "Moderate",
    "reno_months": 24,
    "hold_years_inputs_sheet": 3,
    "hold_years_returns_sheet": 5,
    "sponsor_visits_month": 2,
    "lp_capital": True,
    "closing_costs": Decimal("210000"),
    "reno_budget": Decimal("450000"),
    "reserves": Decimal("250000"),
    "total_project_cost": Decimal("5910000"),
    "current_noi_input": Decimal("448000"),
    "stabilized_noi_input": Decimal("626000"),
    "current_egi": Decimal("1000000"),
    "stabilized_egi": Decimal("1224000"),
    "stabilized_opex_lump": Decimal("450000"),
    "current_opex_implied": Decimal("552000"),
    "loan_amount": Decimal("4550000"),
    "interest_rate": Decimal("0.065"),
    "amort_years": 30,
    "io_months": 0,
    "exit_cap": Decimal("0.07"),
    "selling_costs": Decimal("0.02"),
    "noi_growth": Decimal("0.025"),
    "sponsor_equity": Decimal("600000"),
    "lp_equity": Decimal("760000"),
    "pipeline_units_claimed": Decimal("400"),
    "delivered_12m_claimed": Decimal("0"),
    "bps_2024_parish": Decimal("532"),
    "bps_2025_parish": Decimal("20"),
}

EXCEL_PARITY = {
    "entry_cap": Decimal("0.0896"),
    "price_per_unit": Decimal("41667"),
    "cost_per_unit": Decimal("49250"),
    "annual_debt_service": Decimal("345109"),
    "equity_required": Decimal("1360000"),
    "debt_yield": Decimal("0.1376"),
}

RECONCILED_STABILIZED_NOI = Decimal("774000")
NOI_RECONCILIATION_DELTA = Decimal("148000")

_AS_OF = date(2026, 8, 15)
_SRC = "seller OM / county records"


def _lines(*, justified: bool) -> list[OpexLine]:
    # Distinct per-line dollars (sum to workbook lumps) so reduction messages cannot
    # fan one aggregate across every line item.
    current_by = {
        "taxes": Decimal("65000"),
        "insurance": Decimal("80000"),
        "payroll": Decimal("95000"),
        "rm": Decimal("45000"),
        "turnover": Decimal("40000"),
        "utilities": Decimal("52000"),
        "admin": Decimal("35000"),
        "marketing": Decimal("25000"),
        "management_fee": Decimal("55000"),
        "replacement_reserves": Decimal("60000"),
    }
    stab_by = {
        "taxes": Decimal("70000"),  # LA: taxes at/above current is normal
        "insurance": Decimal("65000"),
        "payroll": Decimal("75000"),
        "rm": Decimal("38000"),
        "turnover": Decimal("32000"),
        "utilities": Decimal("45000"),
        "admin": Decimal("28000"),
        "marketing": Decimal("20000"),
        "management_fee": Decimal("45000"),
        "replacement_reserves": Decimal("32000"),
    }
    codes = (
        ("taxes", "Taxes"),
        ("insurance", "Insurance"),
        ("payroll", "Payroll"),
        ("rm", "Repairs & maintenance"),
        ("turnover", "Turnover"),
        ("utilities", "Utilities"),
        ("admin", "Admin"),
        ("marketing", "Marketing"),
        ("management_fee", "Management fee"),
        ("replacement_reserves", "Replacement reserves"),
    )
    note = "placeholder workbook reduction" if justified else None
    out: list[OpexLine] = []
    for code, name in codes:
        out.append(
            OpexLine(
                code=code,
                name=name,
                current=assumed(current_by[code]),
                stabilized=assumed(stab_by[code]),
                reduction_justification=note,
                quote_status=QuoteStatus.ABSENT if code == "insurance" else QuoteStatus.ESTIMATED,
                named_storm_deductible_pct=Decimal("0.02") if code == "insurance" else None,
            )
        )
    return out


def peppermill_deal(
    *,
    justified_opex: bool = False,
    loan_type: str = "AGENCY",
    fresh: bool = False,
) -> Deal:
    gates = {
        "fatal_environmental": assumed("No"),
        "title": assumed("No"),
        "uninsurable": assumed("No"),
        "structural": assumed("No"),
        "crime": assumed("No"),
        "uncommitted_demand": assumed("No"),
        "employer_concentration": assumed("No"),
        "rents_vs_new": assumed("No"),
        "utilities": assumed("No"),
        "mandate_miles": assumed("No"),
        "other_fatal": assumed("No"),
    }
    return Deal(
        name=assumed(WORKBOOK["name"]),
        address=assumed(VERIFIED["address"])
        if fresh
        else verified(VERIFIED["address"], source=_SRC, as_of=_AS_OF, entered_by="fixture"),
        strategy=assumed("ACQUISITION"),
        units=assumed(VERIFIED["units"])
        if fresh
        else verified(VERIFIED["units"], source=_SRC, as_of=_AS_OF, entered_by="fixture"),
        year_built=assumed(VERIFIED["year_built"])
        if fresh
        else verified(VERIFIED["year_built"], source=_SRC, as_of=_AS_OF, entered_by="fixture"),
        property_class=subjective(WORKBOOK["property_class"]),
        current_occupancy=assumed(WORKBOOK["current_occupancy"]),
        target_stabilized_occupancy=assumed(WORKBOOK["target_stabilized_occupancy"]),
        driving_miles_from_base=assumed(WORKBOOK["driving_miles_from_base"]),
        thesis=assumed(WORKBOOK["thesis"]),
        target_resident=assumed(WORKBOOK["target_resident"]),
        management_plan=assumed(WORKBOOK["management_plan"]),
        reno_intensity=assumed(WORKBOOK["reno_intensity"]),
        reno_months=assumed(WORKBOOK["reno_months"]),
        hold_years=assumed(WORKBOOK["hold_years_inputs_sheet"]),
        sponsor_visits_month=assumed(WORKBOOK["sponsor_visits_month"]),
        lp_capital=assumed(WORKBOOK["lp_capital"]),
        purchase_price=assumed(VERIFIED["purchase_price"]),
        closing_costs=assumed(WORKBOOK["closing_costs"]),
        reno_budget=assumed(WORKBOOK["reno_budget"]),
        reserves=assumed(WORKBOOK["reserves"]),
        current_egi=assumed(WORKBOOK["current_egi"]),
        stabilized_egi=assumed(WORKBOOK["stabilized_egi"]),
        opex_line_items=_lines(justified=justified_opex),
        loan_amount=assumed(WORKBOOK["loan_amount"]),
        interest_rate=assumed(WORKBOOK["interest_rate"]),
        amort_years=assumed(WORKBOOK["amort_years"]),
        io_months=assumed(WORKBOOK["io_months"]),
        loan_type=assumed(loan_type),
        exit_cap=assumed(WORKBOOK["exit_cap"]),
        selling_costs=assumed(WORKBOOK["selling_costs"]),
        noi_growth=assumed(WORKBOOK["noi_growth"]),
        sponsor_equity=assumed(WORKBOOK["sponsor_equity"]),
        lp_equity=assumed(WORKBOOK["lp_equity"]),
        hard_gate_answers=gates,
        scorecard=[
            {"factor": "permanent_job_growth", "rating": 3.0, "weighted": 3.6, "evidence": ""},
            {"factor": "pipeline", "rating": 3.0, "weighted": 2.4, "evidence": ""},
        ],
        supply_pipeline_units=assumed(WORKBOOK["pipeline_units_claimed"]),
        supply_delivered_12m=assumed(WORKBOOK["delivered_12m_claimed"]),
        market_snapshot_address=BEGLIS,
    )
