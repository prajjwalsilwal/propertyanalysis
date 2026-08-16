"""Assemble sections 1-10. Deterministic: same bag => identical text."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from deal_engine.readout.features import FeatureBag
from deal_engine.readout.rules import Fired, fire_rules, gaps_for

__all__ = ["FeatureBag", "Fired", "Readout", "fire_rules", "gaps_for", "render_readout"]

STALE_AFTER = timedelta(days=90)


SECTIONS = (
    ("1", "WHAT THIS IS"),
    ("2", "WHERE IT IS"),
    ("3", "WHO LIVES AROUND IT"),
    ("4", "WHAT THEY CAN PAY"),
    ("5", "WHAT COMPETES"),
    ("6", "WHAT THE ECONOMY DOES"),
    ("7", "WHAT COULD GO WRONG"),
    ("8", "WHAT WE CAN ASSUME"),
    ("9", "WHAT'S BLOCKING"),
    ("10", "WHAT TO GET NEXT"),
)


@dataclass
class Readout:
    sentences: list[Fired]
    sections: dict[str, str]
    text: str
    gaps: list[str]


def render_readout(
    bag: FeatureBag,
    *,
    deal_units: int | None = None,
    year_built: int | None = None,
    asking_price: Decimal | None = None,
    blocking_unverified: list[str] | None = None,
    adapter_runs: list[dict[str, Any]] | None = None,
    hold_years: int | None = None,
    current_occupancy: Decimal | None = None,
    in_place_rent_2br: Decimal | None = None,
) -> Readout:
    fired = fire_rules(
        bag,
        deal_units=deal_units,
        year_built=year_built,
        asking_price=asking_price,
        hold_years=hold_years,
        current_occupancy=current_occupancy,
        in_place_rent_2br=in_place_rent_2br,
    )
    gaps = gaps_for(bag)
    by_section: dict[str, list[str]] = {num: [] for num, _title in SECTIONS}
    if asking_price is not None and deal_units:
        ppu = (asking_price / Decimal(deal_units)).quantize(Decimal("1"))
        by_section["1"].append(
            f"Asking ${asking_price:,.0f} for {deal_units} units (${ppu}/unit)"
            f" [purchase_price; {bag.subject_address}]."
        )
    if year_built:
        by_section["1"].append(f"Year built {year_built} [year_built].")
    by_section["2"].append(
        f"Subject {bag.subject_address}; tract {bag.tract}; rings bound to this address only."
    )
    renter_stock = bag.tract_get("acs_renter_occupied") or bag.ring_get("acs_renter_occupied")
    if renter_stock is not None and renter_stock < Decimal("1000"):
        by_section["3"].append(
            f"sample_size_warning: ACS renter-occupied households are {renter_stock.quantize(Decimal('1'))} "
            "at the reporting geography (under 1000). Treat medians as directional."
        )
    for item in fired:
        tagged = f"{item.sentence} [{', '.join(item.metrics)}; {bag.ring}/{bag.tract}/{bag.county}]"
        by_section[item.section].append(tagged)
        if item.severity == "HIGH":
            by_section["7"].append(tagged)
    block_lines = [f"Missing metric for a silent rule: {name}" for name in gaps]
    for name in blocking_unverified or []:
        block_lines.append(f"Unverified input blocking max_supportable_price: {name}")
    for run in adapter_runs or []:
        if run.get("status") in {"BLOCKED_EXTERNAL", "FAILED"}:
            block_lines.append(
                f"Adapter {run.get('adapter')} {run.get('status')}: {run.get('error') or 'unavailable'}"
            )
    for row in bag.rows:
        retrieved = str(row.get("retrieved_at") or "")
        if retrieved and _stale(retrieved):
            block_lines.append(
                f"Stale observation {row.get('metric_code')} at {row.get('geo_type')}:{row.get('geo_code')} "
                f"retrieved {retrieved} (older than 90 days)"
            )
        moe = row.get("moe")
        value = row.get("value")
        if moe not in (None, "") and value not in (None, ""):
            from deal_engine.readout.stats import wide_moe

            try:
                if wide_moe(Decimal(str(value)), Decimal(str(moe))):
                    block_lines.append(
                        f"Wide MOE (CV>30%) {row.get('metric_code')} at "
                        f"{row.get('geo_type')}:{row.get('geo_code')}: {value} ± {moe}"
                    )
            except InvalidOperation:
                continue
    if not block_lines:
        block_lines.append("No blocking gaps recorded.")
    by_section["9"] = block_lines
    by_section["8"].append(
        "Assumption envelope: market rings and county series may inform defaults; "
        "workbook occupancy, NOI, and debt terms remain ASSUMED until verified."
    )
    by_section["10"] = [
        "Bindable insurance quote with named-storm deductible and five years of loss runs — unblocks the insurance hard gate and OpEx.",
        "Rent roll with voucher flags per unit — unblocks whether tract rent-to-income is subsidy concentration or distress.",
        "Line-item T-12 — unblocks VERIFIED EGI/OpEx and therefore max_supportable_price.",
    ]
    parts: list[str] = []
    section_text: dict[str, str] = {}
    for num, title in SECTIONS:
        body = "\n".join(by_section[num]) if by_section[num] else "not available — no rule fired and no inputs present"
        section_text[num] = body
        parts.append(f"{num}. {title}\n{body}")
    text = "\n\n".join(parts) + "\n"
    return Readout(sentences=fired, sections=section_text, text=text, gaps=gaps)


def _stale(retrieved_at: str) -> bool:
    try:
        stamp = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return datetime.now(UTC) - stamp > STALE_AFTER
