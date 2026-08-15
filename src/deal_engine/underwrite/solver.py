"""Bisect purchase price against every acquisition hurdle. P1 gates emission."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from deal_engine.underwrite.engine import UnderwriteResult, underwrite
from deal_engine.underwrite.model import Deal, OpexLine
from deal_engine.underwrite.policy import load_thresholds
from deal_engine.underwrite.provenance import FieldValue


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


def max_supportable_price(
    deal: Deal, *, ltp: Decimal | None = None
) -> tuple[Decimal | None, str | None]:
    result0 = underwrite(deal, solve_max_price=False)
    if result0.mode == "INDICATIVE_ONLY":
        return None, "unverified_inputs"
    policy = load_thresholds()
    lo = Decimal("1")
    hi = _d(deal.purchase_price.value) * Decimal("2")
    binding = "none"
    best: Decimal | None = None
    for _ in range(40):
        mid = (lo + hi) / Decimal("2")
        trial = underwrite(_with_price(deal, mid, ltp=ltp), solve_max_price=False)
        ok, name = _clears(trial, policy)
        if ok:
            best = mid
            lo = mid
            binding = name
        else:
            hi = mid
            binding = name
    return best, binding


def scenario_grid(deal: Deal) -> list[dict[str, Any]]:
    """Spread across scenarios is the deliverable. P1 still gates a committed max price."""
    names = ("Submitted", "Reconciled", "Base", "Conservative", "Stress")
    base = underwrite(deal, solve_max_price=False)
    if base.mode == "INDICATIVE_ONLY":
        return [
            {
                "name": name,
                "mode": "INDICATIVE_ONLY",
                "max_price": None,
                "binding_constraint": "unverified_inputs",
            }
            for name in names
        ]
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
        rows.append(
            {
                "name": name,
                "mode": base.mode,
                "max_price": price,
                "binding_constraint": constraint,
                "opex_scale": opex_scale,
                "exit_cap": exit_cap,
                "ltp": ltp,
            }
        )
    return rows


def fill_solver_fields(deal: Deal, result: UnderwriteResult) -> None:
    result.scenarios = scenario_grid(deal)
    if result.mode == "INDICATIVE_ONLY":
        return
    price, constraint = max_supportable_price(deal)
    result.max_supportable_price = price
    result.binding_constraint = constraint
    ask = _d(deal.purchase_price.value)
    result.delta_to_ask = None if price is None else price - ask
