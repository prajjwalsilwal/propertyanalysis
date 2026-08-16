"""Corrected underwriting engine. NOI is derived. Unverified inputs cannot emit a max price."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from deal_engine.errors import AddressMismatchError, DealEngineError
from deal_engine.geo.address import require_same_address
from deal_engine.underwrite.excel_parity import annual_debt_service
from deal_engine.underwrite.gates import derive_gate
from deal_engine.underwrite.model import Deal, LoanType
from deal_engine.underwrite.policy import load_thresholds
from deal_engine.underwrite.provenance import InputStatus
from deal_engine.underwrite.returns import hold_returns


class ReconciliationError(DealEngineError):
    def __init__(self, asserted: Decimal, derived: Decimal) -> None:
        delta = asserted - derived
        super().__init__(
            f"asserted NOI {asserted} disagrees with EGI - OpEx {derived} by {delta}"
        )
        self.asserted = asserted
        self.derived = derived
        self.delta = delta


class UnderwriteBlocked(DealEngineError):
    """A hard rule failed (LTP, agency occupancy, OpEx reduction, insurance gate)."""


@dataclass
class UnderwriteResult:
    mode: str
    blocking_unverified: list[str]
    recommendation: str
    verified_count: int
    verified_denominator: int
    confidence_weight: Decimal
    noi_current: Decimal
    noi_stabilized: Decimal
    entry_cap: Decimal
    exit_cap: Decimal
    price_per_unit: Decimal
    cost_per_unit: Decimal
    ltv_on_price: Decimal
    ltc_on_total_cost: Decimal
    ltv_on_stabilized_value: Decimal
    annual_debt_service: Decimal
    debt_yield_current: Decimal
    debt_yield_stabilized: Decimal
    dscr_min: Decimal
    breakeven_occupancy: Decimal
    breakeven_margin: Decimal
    equity_required: Decimal
    warnings: list[str]
    failures: list[str]
    conflicts: list[str]
    gates: list[dict[str, Any]]
    scorecard: dict[str, Any]
    monthly: list[dict[str, Decimal]]
    annual: list[dict[str, Decimal]]
    levered_irr: Decimal
    unlevered_irr: Decimal
    equity_multiple: Decimal
    peak_equity: Decimal
    coc: list[Decimal]
    max_supportable_price: Decimal | None
    binding_constraint: str | None
    delta_to_ask: Decimal | None
    scenarios: list[dict[str, Any]]
    conditional_on: list[str] | None = None
    conditional_price_low: Decimal | None = None
    conditional_price_high: Decimal | None = None
    binding_constraint_low: str | None = None
    binding_constraint_high: str | None = None
    call_sentence: str | None = None


def _d(value: object) -> Decimal:
    return Decimal(str(value))


def opex_total(deal: Deal, *, stabilized: bool) -> Decimal:
    total = Decimal("0")
    for line in deal.opex_line_items:
        total += _d((line.stabilized if stabilized else line.current).value)
    return total


def derive_noi(egi: Decimal, opex: Decimal, *, asserted: Decimal | None = None) -> Decimal:
    derived = egi - opex
    if asserted is not None and asserted != derived:
        raise ReconciliationError(asserted, derived)
    return derived


def _deal_state(deal: Deal) -> str:
    address = str(deal.address.value or "")
    # "City, ST ZIP" — take the two-letter token before ZIP when present.
    parts = [p.strip() for p in address.split(",")]
    if len(parts) >= 2:
        tail = parts[-1].split()
        if tail and len(tail[0]) == 2 and tail[0].isalpha():
            return tail[0].upper()
    return ""


def _check_opex_reduction(deal: Deal) -> list[str]:
    failures: list[str] = []
    state = _deal_state(deal)
    for line in deal.opex_line_items:
        current = _d(line.current.value)
        stab = _d(line.stabilized.value)
        if stab >= current:
            continue
        if line.reduction_justification:
            continue
        pct = (stab - current) / current if current else Decimal("0")
        msg = (
            f"{line.code}: stabilized ${stab:,.0f} vs current ${current:,.0f} "
            f"({pct:+.0%}). Trims below current require a justification note."
        )
        if line.code == "taxes" and state == "LA":
            msg = (
                f"{line.code}: stabilized ${stab:,.0f} vs current ${current:,.0f} "
                f"({pct:+.0%}). Louisiana sale can trigger reassessment — "
                f"stabilized taxes below current is a hard failure without justification."
            )
        failures.append(msg)
    return failures


def _check_loan(deal: Deal, purchase: Decimal, occupancy: Decimal, policy: dict[str, Any]) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    failures: list[str] = []
    loan = _d(deal.loan_amount.value)
    ltp = loan / purchase if purchase else Decimal("0")
    fail_ltp = Decimal(str(policy["acquisition"]["fail_ltp"]))
    warn_ltp = Decimal(str(policy["acquisition"]["warn_ltp"]))
    if ltp > fail_ltp:
        failures.append(f"LTP {ltp} exceeds {fail_ltp}")
    elif ltp > warn_ltp:
        warnings.append(f"LTP {ltp} is above {warn_ltp}")
    loan_type = LoanType(str(deal.loan_type.value))
    if loan_type is LoanType.AGENCY:
        min_occ = Decimal(str(policy["acquisition"]["agency_min_occupancy"]))
        if occupancy < min_occ:
            failures.append(f"AGENCY loan requires occupancy ≥ {min_occ}")
    if loan_type is LoanType.BRIDGE:
        if int(deal.io_months.value) <= 0:
            failures.append("BRIDGE must be interest-only")
    return warnings, failures


def _check_exit_cap(deal: Deal, entry_cap: Decimal, policy: dict[str, Any]) -> tuple[Decimal, list[str], list[str]]:
    warnings: list[str] = []
    failures: list[str] = []
    spread = Decimal(str(policy["acquisition"]["default_exit_cap_spread_bps"])) / Decimal("10000")
    default_exit = entry_cap + spread
    entered = deal.exit_cap.value
    exit_cap = default_exit if entered is None else _d(entered)
    if exit_cap < entry_cap:
        cite = ""
        src = deal.interest_rate.source or ""
        if src.startswith("FRED"):
            cite = f" vs debt series {src}"
        warnings.append(f"EXIT_CAP_RED: compression vs entry cap{cite}")
        if not deal.cap_compression_justification:
            failures.append("exit cap below entry cap requires cap_compression_justification")
    return exit_cap, warnings, failures


def _monthly_occupancy(current: Decimal, target: Decimal, reno_months: int, month_index: int) -> Decimal:
    if reno_months <= 0 or month_index >= reno_months:
        return target
    step = (target - current) / Decimal(reno_months)
    return current + step * Decimal(month_index + 1)


def _lease_up_months(deal: Deal, noi_current: Decimal, noi_stab: Decimal) -> list[dict[str, Decimal]]:
    current_occ = _d(deal.current_occupancy.value)
    target_occ = _d(deal.target_stabilized_occupancy.value)
    reno_months = int(deal.reno_months.value)
    hold_months = int(_d(deal.hold_years.value) * 12)
    current_egi = _d(deal.current_egi.value)
    stab_egi = _d(deal.stabilized_egi.value)
    opex_now = opex_total(deal, stabilized=False)
    opex_stab = opex_total(deal, stabilized=True)
    loan = _d(deal.loan_amount.value)
    rate = _d(deal.interest_rate.value)
    amort = int(deal.amort_years.value)
    io_months = int(deal.io_months.value)
    ads = annual_debt_service(loan, rate, amort)
    monthly_ds_io = loan * rate / Decimal(12)
    monthly_ds_am = ads / Decimal(12)
    rows: list[dict[str, Decimal]] = []
    for m in range(hold_months):
        occ = _monthly_occupancy(current_occ, target_occ, reno_months, m)
        frac = Decimal("1") if target_occ == current_occ else (occ - current_occ) / (target_occ - current_occ)
        frac = min(max(frac, Decimal("0")), Decimal("1"))
        egi = current_egi + (stab_egi - current_egi) * frac
        opex = opex_now + (opex_stab - opex_now) * frac
        noi = egi - opex
        ds = monthly_ds_io if m < io_months else monthly_ds_am
        rows.append(
            {
                "month": Decimal(m + 1),
                "occupancy": occ,
                "egi": egi,
                "opex": opex,
                "noi": noi,
                "debt_service": ds,
                "cash_flow": noi - ds,
            }
        )
    _ = (noi_current, noi_stab)
    return rows


def _roll_annual(monthly: list[dict[str, Decimal]]) -> list[dict[str, Decimal]]:
    by_year: dict[int, list[dict[str, Decimal]]] = {}
    for row in monthly:
        year = int((row["month"] - 1) // 12) + 1
        by_year.setdefault(year, []).append(row)
    out: list[dict[str, Decimal]] = []
    for year, rows in sorted(by_year.items()):
        out.append(
            {
                "year": Decimal(year),
                "noi": sum((r["noi"] for r in rows), Decimal("0")),
                "debt_service": sum((r["debt_service"] for r in rows), Decimal("0")),
                "cash_flow": sum((r["cash_flow"] for r in rows), Decimal("0")),
            }
        )
    return out


def _noi_at_exit(monthly: list[dict[str, Decimal]], noi_growth: Decimal, reno_months: int) -> Decimal:
    if not monthly:
        return Decimal("0")
    last = monthly[-1]
    hold_months = int(last["month"])
    stab_month = min(reno_months, hold_months)
    years_after = max(hold_months - stab_month, 0) / Decimal(12)
    return last["noi"] * Decimal(12) * ((Decimal("1") + noi_growth) ** years_after)


def _breakeven_occupancy(
    opex_stab: Decimal, ads: Decimal, stab_egi: Decimal, target_occ: Decimal
) -> Decimal:
    gpr = stab_egi / target_occ if target_occ else stab_egi
    if gpr <= 0:
        return Decimal("1")
    return (opex_stab + ads) / gpr


def _p1_blocking(deal: Deal) -> list[str]:
    blocked: list[str] = []
    mapping = {
        "purchase_price": deal.purchase_price,
        "current_egi": deal.current_egi,
        "current_occupancy": deal.current_occupancy,
        "units": deal.units,
    }
    for name, field in mapping.items():
        if field.status is not InputStatus.VERIFIED:
            blocked.append(name)
    if any(line.current.status is not InputStatus.VERIFIED for line in deal.opex_line_items):
        blocked.append("opex_line_items")
    return blocked


def _confidence(deal: Deal, policy: dict[str, Any]) -> tuple[str, int, int, Decimal]:
    ranks: dict[str, int] = policy["sensitivity_rank"]
    fields = {
        "exit_cap": deal.exit_cap,
        "current_egi": deal.current_egi,
        "opex_line_items": deal.opex_line_items[0].current if deal.opex_line_items else deal.current_egi,
        "purchase_price": deal.purchase_price,
        "current_occupancy": deal.current_occupancy,
        "loan_amount": deal.loan_amount,
        "interest_rate": deal.interest_rate,
        "units": deal.units,
        "hold_years": deal.hold_years,
        "reno_budget": deal.reno_budget,
        "reno_months": deal.reno_months,
        "selling_costs": deal.selling_costs,
        "noi_growth": deal.noi_growth,
        "marketing": next((ln.current for ln in deal.opex_line_items if ln.code == "marketing"), deal.current_egi),
    }
    denom = len(ranks)
    verified_n = 0
    weight_have = Decimal("0")
    weight_all = Decimal("0")
    for name, rank in ranks.items():
        field = fields[name]
        inv = Decimal(len(ranks) + 1 - rank)
        weight_all += inv
        if field.status is InputStatus.VERIFIED:
            verified_n += 1
            weight_have += inv
    frac = weight_have / weight_all if weight_all else Decimal("0")
    prefix = f"{verified_n} of {denom} inputs verified"
    if verified_n == 0:
        rec = f"WATCH (ASSUMPTIONS ONLY — {prefix})"
    elif verified_n < denom:
        rec = f"WATCH (MIXED — {prefix})"
    else:
        rec = f"WATCH (VERIFIED — {prefix})"
    return rec, verified_n, denom, frac


def _scorecard(deal: Deal) -> dict[str, Any]:
    """Rubric from evidenced gates + sourced scorecard rows. Hidden until of > 0."""
    from deal_engine.underwrite.gates import GATE_SPECS, derive_gate, evidence_present_and_fresh

    rows: list[dict[str, Any]] = []
    for key, answer in deal.hard_gate_answers.items():
        gate = derive_gate(deal, key, answer.value)
        if gate["answer"] == "UNKNOWN":
            continue
        spec = GATE_SPECS.get(key)
        if spec is None or not evidence_present_and_fresh(deal, spec):
            continue
        rating = Decimal("4") if gate["answer"] == "NO" else Decimal("1")
        rows.append(
            {
                "factor": f"gate:{key}",
                "rating": float(rating),
                "weighted": float(rating),
                "evidence": f"answer={gate['answer']}; fresh required artifact",
                "source": "HARD_GATE",
            }
        )
    for row in deal.scorecard:
        if row.get("evidence"):
            rows.append(row)
    if not rows:
        return {
            "rated": 0,
            "of": 0,
            "unrated": 0,
            "total": None,
            "display": None,
            "hidden": True,
        }
    total = sum(Decimal(str(row.get("weighted", row.get("rating", 0)))) for row in rows)
    return {
        "rated": len(rows),
        "of": len(rows),
        "unrated": 0,
        "total": total,
        "display": f"{len(rows)} of {len(rows)} rated",
        "hidden": False,
        "rows": rows,
    }


def underwrite(
    deal: Deal,
    *,
    market_bps_t12: Decimal | None = None,
    market_snapshot_address: str | None = None,
    solve_max_price: bool = True,
) -> UnderwriteResult:
    policy = load_thresholds()
    snapshot_addr = market_snapshot_address or deal.market_snapshot_address
    if snapshot_addr:
        try:
            require_same_address(str(deal.address.value), snapshot_addr)
        except AddressMismatchError:
            raise
    warnings: list[str] = []
    failures: list[str] = []
    conflicts: list[str] = []
    failures.extend(_check_opex_reduction(deal))
    purchase = _d(deal.purchase_price.value)
    units = _d(deal.units.value)
    current_egi = _d(deal.current_egi.value)
    stab_egi = _d(deal.stabilized_egi.value)
    opex_now = opex_total(deal, stabilized=False)
    opex_stab = opex_total(deal, stabilized=True)
    noi_current = derive_noi(current_egi, opex_now)
    noi_stab = derive_noi(stab_egi, opex_stab, asserted=deal.asserted_noi)
    closing = _d(deal.closing_costs.value)
    reno = _d(deal.reno_budget.value)
    reserves = _d(deal.reserves.value)
    total_cost = purchase + closing + reno + reserves
    loan = _d(deal.loan_amount.value)
    occupancy = _d(deal.current_occupancy.value)
    loan_warns, loan_fails = _check_loan(deal, purchase, occupancy, policy)
    warnings.extend(loan_warns)
    failures.extend(loan_fails)
    entry_cap = noi_current / purchase if purchase else Decimal("0")
    exit_cap, cap_warns, cap_fails = _check_exit_cap(deal, entry_cap, policy)
    warnings.extend(cap_warns)
    failures.extend(cap_fails)
    ads = annual_debt_service(loan, _d(deal.interest_rate.value), int(deal.amort_years.value))
    monthly = _lease_up_months(deal, noi_current, noi_stab)
    annual = _roll_annual(monthly)
    noi_exit = _noi_at_exit(monthly, _d(deal.noi_growth.value), int(deal.reno_months.value))
    dscr_min = min((row["noi"] / row["debt_service"] for row in monthly if row["debt_service"]), default=Decimal("0"))
    target_occ = _d(deal.target_stabilized_occupancy.value)
    be_occ = _breakeven_occupancy(opex_stab, ads, stab_egi, target_occ)
    be_margin = occupancy - be_occ
    if be_margin < Decimal(str(policy["acquisition"]["breakeven_margin_red_points"])):
        warnings.append("BREAKEVEN_MARGIN_RED")
    stab_value = noi_stab / exit_cap if exit_cap else Decimal("0")
    gates: list[dict[str, Any]] = []
    for key, answer in deal.hard_gate_answers.items():
        gates.append(derive_gate(deal, key, answer.value))
    claimed = deal.supply_pipeline_units.value
    delivered = deal.supply_delivered_12m.value
    if market_bps_t12 is not None and market_bps_t12 > 0:
        threshold = Decimal(str(policy["acquisition"]["supply_conflict_pct"]))
        if claimed is not None:
            rel = abs(_d(claimed) - market_bps_t12) / market_bps_t12
            if rel > threshold:
                conflicts.append("DATA_CONFLICT: supply vs BPS")
        if delivered is not None:
            rel_d = abs(_d(delivered) - market_bps_t12) / market_bps_t12
            if rel_d > threshold:
                conflicts.append("DATA_CONFLICT: delivered-12m vs BPS")
    rec, n_ver, denom, conf = _confidence(deal, policy)
    if conflicts:
        rec = rec.replace("PURSUE", "WATCH")
        if "PURSUE" not in rec:
            rec = rec.replace("WATCH", "WATCH", 1)
    blocking = _p1_blocking(deal)
    mode = "INDICATIVE_ONLY" if blocking else "COMMITTED"
    score = _scorecard(deal)
    equity = total_cost - loan
    returns = hold_returns(
        deal,
        monthly=monthly,
        noi_at_exit=noi_exit,
        exit_cap=exit_cap,
        total_cost=total_cost,
        equity=equity,
    )
    result = UnderwriteResult(
        mode=mode,
        blocking_unverified=blocking,
        recommendation=rec,
        verified_count=n_ver,
        verified_denominator=denom,
        confidence_weight=conf,
        noi_current=noi_current,
        noi_stabilized=noi_stab,
        entry_cap=entry_cap,
        exit_cap=exit_cap,
        price_per_unit=purchase / units if units else Decimal("0"),
        cost_per_unit=total_cost / units if units else Decimal("0"),
        ltv_on_price=loan / purchase if purchase else Decimal("0"),
        ltc_on_total_cost=loan / total_cost if total_cost else Decimal("0"),
        ltv_on_stabilized_value=loan / stab_value if stab_value else Decimal("0"),
        annual_debt_service=ads,
        debt_yield_current=noi_current / loan if loan else Decimal("0"),
        debt_yield_stabilized=noi_stab / loan if loan else Decimal("0"),
        dscr_min=dscr_min,
        breakeven_occupancy=be_occ,
        breakeven_margin=be_margin,
        equity_required=equity,
        warnings=warnings,
        failures=failures,
        conflicts=conflicts,
        gates=gates,
        scorecard=score,
        monthly=monthly,
        annual=annual,
        levered_irr=returns.levered_irr,
        unlevered_irr=returns.unlevered_irr,
        equity_multiple=returns.equity_multiple,
        peak_equity=returns.peak_equity,
        coc=returns.coc,
        max_supportable_price=None,
        binding_constraint=None,
        delta_to_ask=None,
        scenarios=[],
    )
    if solve_max_price:
        from deal_engine.underwrite.solver import fill_solver_fields

        fill_solver_fields(deal, result)
    return result
