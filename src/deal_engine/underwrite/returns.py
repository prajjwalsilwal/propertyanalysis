"""Hold-period returns. IRR is annualized from monthly cash flows plus exit."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from deal_engine.underwrite.model import Deal


def _d(value: object) -> Decimal:
    return Decimal(str(value))


def loan_balance_at_month(
    principal: Decimal,
    annual_rate: Decimal,
    amort_years: int,
    io_months: int,
    month: int,
) -> Decimal:
    if month <= io_months:
        return principal
    amort_month = month - io_months
    n = amort_years * 12
    k = min(amort_month, n)
    monthly = annual_rate / Decimal(12)
    if monthly == 0:
        return principal * (Decimal(n - k) / Decimal(n))
    factor = (Decimal(1) + monthly) ** n
    return principal * (((Decimal(1) + monthly) ** n) - ((Decimal(1) + monthly) ** k)) / (factor - Decimal(1))


def monthly_irr(cashflows: list[Decimal]) -> Decimal:
    """Bisection on monthly rate; return effective annual."""

    def npv(rate: Decimal) -> Decimal:
        total = Decimal("0")
        for t, cf in enumerate(cashflows):
            total += cf / ((Decimal("1") + rate) ** t)
        return total

    lo, hi = Decimal("-0.5"), Decimal("2")
    n_lo, n_hi = npv(lo), npv(hi)
    if n_lo == 0:
        r_m = lo
    elif n_hi == 0:
        r_m = hi
    elif n_lo * n_hi > 0:
        r_m = Decimal("0") if abs(n_lo) < abs(n_hi) else lo
    else:
        r_m = lo
        for _ in range(80):
            mid = (lo + hi) / Decimal("2")
            n_mid = npv(mid)
            if n_lo * n_mid <= 0:
                hi = mid
                n_hi = n_mid
            else:
                lo = mid
                n_lo = n_mid
            r_m = (lo + hi) / Decimal("2")
    return (Decimal("1") + r_m) ** 12 - Decimal("1")


@dataclass(frozen=True)
class HoldReturns:
    levered_irr: Decimal
    unlevered_irr: Decimal
    equity_multiple: Decimal
    peak_equity: Decimal
    coc: list[Decimal]
    exit_value: Decimal
    net_proceeds: Decimal
    loan_balance_at_exit: Decimal


def hold_returns(
    deal: Deal,
    *,
    monthly: list[dict[str, Decimal]],
    noi_at_exit: Decimal,
    exit_cap: Decimal,
    total_cost: Decimal,
    equity: Decimal,
) -> HoldReturns:
    selling = _d(deal.selling_costs.value)
    exit_value = noi_at_exit / exit_cap if exit_cap else Decimal("0")
    balance = loan_balance_at_month(
        _d(deal.loan_amount.value),
        _d(deal.interest_rate.value),
        int(deal.amort_years.value),
        int(deal.io_months.value),
        int(monthly[-1]["month"]) if monthly else 0,
    )
    net_proceeds = exit_value * (Decimal("1") - selling) - balance
    levered = [-equity]
    unlevered = [-total_cost]
    for row in monthly:
        levered.append(row["cash_flow"])
        unlevered.append(row["noi"])
    if levered:
        levered[-1] += net_proceeds
    if unlevered:
        unlevered[-1] += exit_value * (Decimal("1") - selling)
    ops = sum((row["cash_flow"] for row in monthly), Decimal("0"))
    em = (ops + net_proceeds) / equity if equity else Decimal("0")
    by_year: dict[int, Decimal] = {}
    for row in monthly:
        year = int((row["month"] - 1) // 12) + 1
        by_year[year] = by_year.get(year, Decimal("0")) + row["cash_flow"]
    coc = [by_year[year] / equity if equity else Decimal("0") for year in sorted(by_year)]
    return HoldReturns(
        levered_irr=monthly_irr(levered),
        unlevered_irr=monthly_irr(unlevered),
        equity_multiple=em,
        peak_equity=equity,
        coc=coc,
        exit_value=exit_value,
        net_proceeds=net_proceeds,
        loan_balance_at_exit=balance,
    )
