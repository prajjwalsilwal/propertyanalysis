"""Excel parity on the workbook's own inputs, before the twelve corrections."""

from __future__ import annotations

from decimal import Decimal

from tests.fixtures.peppermill import EXCEL_PARITY, VERIFIED, WORKBOOK

from deal_engine.underwrite.excel_parity import workbook_screening_metrics


def test_excel_parity_on_workbook_inputs() -> None:
    got = workbook_screening_metrics(
        purchase_price=VERIFIED["purchase_price"],
        units=Decimal(VERIFIED["units"]),
        total_project_cost=WORKBOOK["total_project_cost"],
        current_noi_input=WORKBOOK["current_noi_input"],
        stabilized_noi_input=WORKBOOK["stabilized_noi_input"],
        loan_amount=WORKBOOK["loan_amount"],
        interest_rate=WORKBOOK["interest_rate"],
        amort_years=int(WORKBOOK["amort_years"]),
    )
    assert got["entry_cap"] == EXCEL_PARITY["entry_cap"]
    assert got["price_per_unit"] == EXCEL_PARITY["price_per_unit"]
    assert got["cost_per_unit"] == EXCEL_PARITY["cost_per_unit"]
    assert got["annual_debt_service"] == EXCEL_PARITY["annual_debt_service"]
    assert got["equity_required"] == EXCEL_PARITY["equity_required"]
    assert got["debt_yield"] == EXCEL_PARITY["debt_yield"]
