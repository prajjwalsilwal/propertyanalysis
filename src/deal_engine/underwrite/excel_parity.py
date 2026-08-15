"""Excel screening reconstruction. Uses the workbook's NOI *input* — the engine does not."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def annual_debt_service(principal: Decimal, annual_rate: Decimal, amort_years: int) -> Decimal:
    months = Decimal(amort_years * 12)
    monthly = annual_rate / Decimal(12)
    if monthly == 0:
        return principal / Decimal(amort_years)
    factor = (Decimal(1) + monthly) ** months
    payment = principal * (monthly * factor) / (factor - Decimal(1))
    return payment * Decimal(12)


def workbook_screening_metrics(
    *,
    purchase_price: Decimal,
    units: Decimal,
    total_project_cost: Decimal,
    current_noi_input: Decimal,
    stabilized_noi_input: Decimal,
    loan_amount: Decimal,
    interest_rate: Decimal,
    amort_years: int,
) -> dict[str, Decimal]:
    ads = annual_debt_service(loan_amount, interest_rate, amort_years)
    return {
        "entry_cap": (current_noi_input / purchase_price).quantize(Decimal("0.0001")),
        "price_per_unit": (purchase_price / units).quantize(Decimal("1"), rounding=ROUND_HALF_UP),
        "cost_per_unit": (total_project_cost / units).quantize(Decimal("1")),
        "annual_debt_service": ads.quantize(Decimal("1"), rounding=ROUND_HALF_UP),
        "equity_required": total_project_cost - loan_amount,
        "debt_yield": (stabilized_noi_input / loan_amount).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
    }
