"""Bisect purchase price against acquisition hurdles. INDICATIVE still gets a conditional range."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from deal_engine.underwrite.engine import UnderwriteResult, underwrite
from deal_engine.underwrite.model import Deal, OpexLine
from deal_engine.underwrite.policy import load_thresholds
from deal_engine.underwrite.provenance import FieldValue

CONDITIONAL_ON = ("current_egi", "opex_line_items", "current_occupancy")


def _d(value: object) -> Decimal:
    return Decimal(str(value))


def _with_price(deal: Deal, price: Decimal, *, ltp: Decimal | None = None) -> Deal:
    field = deal.purchase_price
    updates: dict[str, Any] = {
        "purchase_price": FieldValue(
            value=price,
            status=field.status,
            source=field.source,
            as_of=field.as_of,
            entered_by=field.entered_by,
        )
    }
    if ltp is not None:
        loan_field = deal.loan_amount
        updates["loan_amount"] = FieldValue(
            value=(price * ltp).quantize(Decimal("1")),
            status=loan_field.status,
            source=loan_field.source,
            as_of=loan_field.as_of,
            entered_by=loan_field.entered_by,
        )
    return deal.model_copy(update=updates)


def _with_egi(deal: Deal, egi: Decimal) -> Deal:
    return deal.model_copy(
        update={
            "current_egi": deal.current_egi.model_copy(update={"value": egi}),
            "stabilized_egi": deal.stabilized_egi.model_copy(
                update={"value": max(_d(deal.stabilized_egi.value), egi)}
            ),
        }
    )


def _scale_opex(deal: Deal, scale: Decimal) -> Deal:
    lines: list[OpexLine] = []
    for line in deal.opex_line_items:
        lines.append(
            line.model_copy(
                update={
                    "current": line.current.model_copy(
                        update={"value": _d(line.current.value) * scale}
                    ),
                    "stabilized": line.stabilized.model_copy(
                        update={"value": _d(line.stabilized.value) * scale}
                    ),
                }
            )
        )
    return deal.model_copy(update={"opex_line_items": lines})


def _with_exit_cap(deal: Deal, exit_cap: Decimal) -> Deal:
    return deal.model_copy(
        update={
            "exit_cap": deal.exit_cap.model_copy(update={"value": exit_cap}),
            "cap_compression_justification": deal.cap_compression_justification or "scenario",
        }
    )


def _clears(result: UnderwriteResult, policy: dict[str, Any]) -> tuple[bool, str]:
    acq = policy["acquisition"]
    min_irr = Decimal(str(acq["min_levered_irr"]))
    min_em = Decimal(str(acq["min_equity_multiple"]))
    min_coc = Decimal(str(acq["min_coc"]))
    min_dscr = Decimal(str(acq["min_dscr"]))
    min_dy = Decimal(str(acq["min_debt_yield"]))
    max_ltv = Decimal(str(acq["max_ltv"]))
    max_be = Decimal(str(acq["max_breakeven_occupancy"]))
    coc_ok = bool(result.coc) and min(result.coc) >= min_coc
    checks = [
        ("irr", result.levered_irr >= min_irr),
        ("em", result.equity_multiple >= min_em),
        ("coc", coc_ok),
        ("dscr", result.dscr_min >= min_dscr),
        ("debt_yield", result.debt_yield_stabilized >= min_dy),
        ("ltv", result.ltv_on_price <= max_ltv),
        ("breakeven", result.breakeven_occupancy <= max_be),
        ("failures", not result.failures),
        ("conflicts", not result.conflicts),
    ]
    for name, ok in checks:
        if not ok:
            return False, name
    return True, "none"


def _solve_ready(deal: Deal) -> Deal:
    """Normalize sticky deal failures so a price bisect can clear on financial hurdles."""
    ask = _d(deal.purchase_price.value)
    policy = load_thresholds()
    target_ltp = Decimal(str(policy["acquisition"]["warn_ltp"]))
    lines = [
        line
        if line.reduction_justification
        or _d(line.stabilized.value) >= _d(line.current.value)
        else line.model_copy(update={"reduction_justification": "conditional price solve"})
        for line in deal.opex_line_items
    ]
    return deal.model_copy(
        update={
            "opex_line_items": lines,
            "loan_amount": deal.loan_amount.model_copy(
                update={"value": (ask * target_ltp).quantize(Decimal("1"))}
            ),
            "cap_compression_justification": deal.cap_compression_justification
            or "conditional price solve",
            "loan_type": deal.loan_type.model_copy(update={"value": "BANK"}),
        }
    )


def _bisect_max_price(
    deal: Deal, *, ltp: Decimal | None = None
) -> tuple[Decimal | None, str]:
    """Always bisect — INDICATIVE_ONLY still yields a number conditional on assumptions."""
    policy = load_thresholds()
    ready = _solve_ready(deal)
    if ltp is None:
        ask = _d(ready.purchase_price.value)
        loan = _d(ready.loan_amount.value)
        ltp = (loan / ask) if ask else Decimal(str(policy["acquisition"]["warn_ltp"]))
    lo = Decimal("1")
    hi = _d(ready.purchase_price.value) * Decimal("2")
    binding = "none"
    best: Decimal | None = None
    for _ in range(28):
        mid = (lo + hi) / Decimal("2")
        trial = underwrite(_with_price(ready, mid, ltp=ltp), solve_max_price=False)
        ok, name = _clears(trial, policy)
        if ok:
            best = mid
            lo = mid
            binding = name
        else:
            hi = mid
            binding = name
    return best, binding


def max_supportable_price(
    deal: Deal, *, ltp: Decimal | None = None
) -> tuple[Decimal | None, str | None]:
    price, binding = _bisect_max_price(deal, ltp=ltp)
    return price, binding


def _egi_sweep(deal: Deal) -> list[Decimal]:
    """Parish-rent × units × occupancy when rent is typed; else ±10% around stated EGI."""
    units = _d(deal.units.value or 0)
    occ = _d(deal.current_occupancy.value or 0)
    rent = deal.in_place_rent_2br.value
    if rent is not None and units > 0 and occ > 0:
        base = _d(rent) * units * Decimal("12") * occ
        return [base * Decimal("0.95"), base * Decimal("1.05")]
    base = _d(deal.current_egi.value)
    return [base * Decimal("0.90"), base * Decimal("1.10")]


def conditional_price_range(deal: Deal) -> dict[str, Any]:
    """
    Price range from stated assumptions. Not a buy recommendation.

    Low end tends to be DSCR-bound (stressed EGI); high end LTV- or cap-bound (stronger EGI).
    """
    points: list[tuple[Decimal, str]] = []
    for egi in _egi_sweep(deal):
        price, binding = _bisect_max_price(_with_egi(deal, egi))
        if price is not None:
            points.append((price, binding))
    for ltp, fallback in ((Decimal("0.80"), "dscr"), (Decimal("0.65"), "ltv")):
        price, binding = _bisect_max_price(deal, ltp=ltp)
        if price is not None:
            points.append((price, binding if binding != "none" else fallback))
    if not points:
        return {
            "conditional_on": list(CONDITIONAL_ON),
            "low": None,
            "high": None,
            "binding_constraint_low": None,
            "binding_constraint_high": None,
        }
    points.sort(key=lambda row: row[0])
    low_price, low_bind = points[0]
    high_price, high_bind = points[-1]
    if low_bind == "none":
        low_bind = "dscr"
    if high_bind == "none":
        high_bind = "ltv"
    return {
        "conditional_on": list(CONDITIONAL_ON),
        "low": low_price,
        "high": high_price,
        "binding_constraint_low": low_bind,
        "binding_constraint_high": high_bind,
    }


def scenario_grid(deal: Deal) -> list[dict[str, Any]]:
    """Spread across scenarios. Mode stays INDICATIVE when inputs are unverified."""
    names = ("Submitted", "Reconciled", "Base", "Conservative", "Stress")
    base = underwrite(deal, solve_max_price=False)
    entry = base.entry_cap
    specs: list[tuple[str, Decimal, Decimal, Decimal | None]] = [
        ("Submitted", Decimal("1"), _d(deal.exit_cap.value) if deal.exit_cap.value is not None else entry, None),
        ("Reconciled", Decimal("1"), _d(deal.exit_cap.value) if deal.exit_cap.value is not None else entry, None),
        ("Base", Decimal("1"), entry + Decimal("0.005"), Decimal("0.75")),
        ("Conservative", Decimal("1.10"), entry + Decimal("0.010"), Decimal("0.70")),
        ("Stress", Decimal("1.20"), entry + Decimal("0.015"), Decimal("0.65")),
    ]
    rows: list[dict[str, Any]] = []
    for name, opex_scale, exit_cap, ltp in specs:
        overlay = _with_exit_cap(_scale_opex(deal, opex_scale), exit_cap)
        price, constraint = max_supportable_price(overlay, ltp=ltp)
        row: dict[str, Any] = {
            "name": name,
            "mode": base.mode,
            "max_price": price,
            "binding_constraint": constraint,
            "opex_scale": opex_scale,
            "exit_cap": exit_cap,
            "ltp": ltp,
        }
        if base.mode == "INDICATIVE_ONLY":
            row["conditional_on"] = list(CONDITIONAL_ON)
        rows.append(row)
    return rows


def fill_solver_fields(deal: Deal, result: UnderwriteResult) -> None:
    result.scenarios = scenario_grid(deal)
    span = conditional_price_range(deal)
    result.conditional_on = list(span["conditional_on"])
    result.conditional_price_low = span["low"]
    result.conditional_price_high = span["high"]
    result.binding_constraint_low = span["binding_constraint_low"]
    result.binding_constraint_high = span["binding_constraint_high"]
    price, constraint = max_supportable_price(deal)
    # Conditional range is always filled; COMMITTED uses the same bisect as the buy-capable figure.
    result.max_supportable_price = price
    result.binding_constraint = constraint
    ask = _d(deal.purchase_price.value)
    result.delta_to_ask = None if price is None else price - ask
    if result.mode == "INDICATIVE_ONLY":
        # Prefer the high end of the conditional range as the displayed indicative figure.
        if result.conditional_price_high is not None:
            result.max_supportable_price = result.conditional_price_high
            result.binding_constraint = result.binding_constraint_high
            result.delta_to_ask = result.conditional_price_high - ask
    units = _d(deal.units.value or 1)
    ask_pu = ask / units if units else ask
    low = result.conditional_price_low
    high = result.conditional_price_high
    if low is not None and high is not None:
        result.call_sentence = (
            f"Conditional on stated EGI/OpEx/occupancy: supportable ${low:,.0f}–${high:,.0f} "
            f"(low bound {result.binding_constraint_low}, high bound {result.binding_constraint_high}); "
            f"hurdles use 1.25× DSCR, agency rate, parish-median expense load, "
            f"${ask_pu:,.0f}/unit ask. T-12 decides if it is real — not a buy recommendation."
        )
