"""Monte Carlo on exit cap, OpEx, lease-up, rent, capex, and Louisiana insurance."""

from __future__ import annotations

import math
import random
from decimal import Decimal
from typing import Any

from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.model import Deal, OpexLine
from deal_engine.underwrite.policy import load_thresholds
from deal_engine.underwrite.solver import _clears


def _d(value: object) -> Decimal:
    return Decimal(str(value))


def _percentile(sorted_vals: list[Decimal], p: float) -> Decimal:
    if not sorted_vals:
        return Decimal("0")
    idx = round((len(sorted_vals) - 1) * p)
    idx = min(max(idx, 0), len(sorted_vals) - 1)
    return sorted_vals[idx]


def _lognormal(rng: random.Random, sigma: float) -> Decimal:
    return Decimal(str(math.exp(rng.gauss(0.0, sigma))))


def _apply_draw(
    deal: Deal,
    *,
    exit_cap: Decimal,
    opex_mult: Decimal,
    reno_months: int,
    egi_mult: Decimal,
    capex_mult: Decimal,
    ins_mult: Decimal,
) -> Deal:
    lines: list[OpexLine] = []
    for line in deal.opex_line_items:
        cur = _d(line.current.value) * opex_mult
        stab = _d(line.stabilized.value) * opex_mult
        if line.code == "insurance":
            cur *= ins_mult
            stab *= ins_mult
        lines.append(
            line.model_copy(
                update={
                    "current": line.current.model_copy(update={"value": cur}),
                    "stabilized": line.stabilized.model_copy(update={"value": stab}),
                }
            )
        )
    return deal.model_copy(
        update={
            "exit_cap": deal.exit_cap.model_copy(update={"value": exit_cap}),
            "cap_compression_justification": deal.cap_compression_justification or "monte_carlo",
            "opex_line_items": lines,
            "reno_months": deal.reno_months.model_copy(update={"value": reno_months}),
            "current_egi": deal.current_egi.model_copy(
                update={"value": _d(deal.current_egi.value) * egi_mult}
            ),
            "stabilized_egi": deal.stabilized_egi.model_copy(
                update={"value": _d(deal.stabilized_egi.value) * egi_mult}
            ),
            "reno_budget": deal.reno_budget.model_copy(
                update={"value": _d(deal.reno_budget.value) * capex_mult}
            ),
        }
    )


def monte_carlo(
    deal: Deal,
    *,
    runs: int = 10_000,
    seed: int | None = None,
    lihtc_max_rent_2br_60: Decimal | None = None,
) -> dict[str, Any]:
    rng = random.Random(seed)
    policy = load_thresholds()
    base_exit = _d(deal.exit_cap.value) if deal.exit_cap.value is not None else Decimal("0.09")
    base_reno = int(deal.reno_months.value)
    irrs: list[Decimal] = []
    ems: list[Decimal] = []
    dscrs: list[Decimal] = []
    clears = 0
    for _ in range(runs):
        exit_cap = max(Decimal("0.03"), base_exit + Decimal(str(rng.gauss(0.0, 0.0075))))
        opex_mult = _lognormal(rng, 0.12)
        reno = int(rng.triangular(max(base_reno * 0.5, 1), base_reno * 1.5, base_reno))
        egi_mult = Decimal(str(max(0.7, rng.gauss(1.0, 0.05))))
        if lihtc_max_rent_2br_60 is not None:
            egi_mult = min(egi_mult, Decimal("1.15"))
        capex_mult = _lognormal(rng, 0.25)
        ins_mult = _lognormal(rng, 0.35)
        trial = underwrite(
            _apply_draw(
                deal,
                exit_cap=exit_cap,
                opex_mult=opex_mult,
                reno_months=max(reno, 1),
                egi_mult=egi_mult,
                capex_mult=capex_mult,
                ins_mult=ins_mult,
            ),
            solve_max_price=False,
        )
        irrs.append(trial.levered_irr)
        ems.append(trial.equity_multiple)
        dscrs.append(trial.dscr_min)
        if _clears(trial, policy)[0]:
            clears += 1
    irrs.sort()
    ems.sort()
    dscrs.sort()
    tornado = _tornado(deal)
    return {
        "runs": runs,
        "irr": {
            "p10": _percentile(irrs, 0.10),
            "p50": _percentile(irrs, 0.50),
            "p90": _percentile(irrs, 0.90),
        },
        "em": {
            "p10": _percentile(ems, 0.10),
            "p50": _percentile(ems, 0.50),
            "p90": _percentile(ems, 0.90),
        },
        "dscr_min": {
            "p10": _percentile(dscrs, 0.10),
            "p50": _percentile(dscrs, 0.50),
            "p90": _percentile(dscrs, 0.90),
        },
        "probability_of_clearing_hurdle": clears / runs if runs else 0.0,
        "tornado": tornado,
    }


def _tornado(deal: Deal) -> list[dict[str, Any]]:
    base = underwrite(deal, solve_max_price=False)
    factors: list[tuple[str, Deal, Deal]] = [
        (
            "exit_cap",
            _apply_draw(
                deal,
                exit_cap=_d(deal.exit_cap.value) * Decimal("0.9"),
                opex_mult=Decimal("1"),
                reno_months=int(deal.reno_months.value),
                egi_mult=Decimal("1"),
                capex_mult=Decimal("1"),
                ins_mult=Decimal("1"),
            ),
            _apply_draw(
                deal,
                exit_cap=_d(deal.exit_cap.value) * Decimal("1.1"),
                opex_mult=Decimal("1"),
                reno_months=int(deal.reno_months.value),
                egi_mult=Decimal("1"),
                capex_mult=Decimal("1"),
                ins_mult=Decimal("1"),
            ),
        ),
        (
            "opex",
            _apply_draw(
                deal,
                exit_cap=_d(deal.exit_cap.value),
                opex_mult=Decimal("0.9"),
                reno_months=int(deal.reno_months.value),
                egi_mult=Decimal("1"),
                capex_mult=Decimal("1"),
                ins_mult=Decimal("1"),
            ),
            _apply_draw(
                deal,
                exit_cap=_d(deal.exit_cap.value),
                opex_mult=Decimal("1.1"),
                reno_months=int(deal.reno_months.value),
                egi_mult=Decimal("1"),
                capex_mult=Decimal("1"),
                ins_mult=Decimal("1"),
            ),
        ),
        (
            "egi",
            _apply_draw(
                deal,
                exit_cap=_d(deal.exit_cap.value),
                opex_mult=Decimal("1"),
                reno_months=int(deal.reno_months.value),
                egi_mult=Decimal("0.9"),
                capex_mult=Decimal("1"),
                ins_mult=Decimal("1"),
            ),
            _apply_draw(
                deal,
                exit_cap=_d(deal.exit_cap.value),
                opex_mult=Decimal("1"),
                reno_months=int(deal.reno_months.value),
                egi_mult=Decimal("1.1"),
                capex_mult=Decimal("1"),
                ins_mult=Decimal("1"),
            ),
        ),
    ]
    ranked: list[dict[str, Any]] = []
    for name, low_deal, high_deal in factors:
        low = underwrite(low_deal, solve_max_price=False)
        high = underwrite(high_deal, solve_max_price=False)
        swing = abs(high.levered_irr - low.levered_irr)
        ranked.append(
            {
                "factor": name,
                "swing": swing,
                "low_irr": low.levered_irr,
                "high_irr": high.levered_irr,
                "base_irr": base.levered_irr,
            }
        )
    ranked.sort(key=lambda row: row["swing"], reverse=True)
    return ranked
