"""Decision-maker memo over a fired readout. No LLM. Rings never substitute."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from deal_engine.readout.features import FeatureBag
from deal_engine.readout.rules import Fired

__all__ = [
    "CHECKLIST",
    "NEXT_DOCUMENTS",
    "SEVERITY_RANK",
    "SNAPSHOT_GEOS",
    "SNAPSHOT_METRICS",
    "MemoView",
    "build_memo",
]

SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "INFO": 3}

SNAPSHOT_GEOS = ("1mi", "3mi", "5mi", "tract", "county")

SNAPSHOT_METRICS: tuple[tuple[str, str], ...] = (
    ("acs_median_hh_income_renter", "Typical renter income"),
    ("acs_median_gross_rent", "Typical rent"),
    ("rent_to_income_gap", "Rent vs what renters can pay"),
    ("rent_burden_gt30", "Share of renters stretched on rent"),
    ("acs_renter_occupied", "Renter households"),
    ("hud_fmr_2br", "HUD fair-market rent, 2 bedroom"),
    ("lihtc_max_rent_2br_60", "Tax-credit rent cap, 2 bedroom"),
    ("bps_mf_units_t36m", "New apartments permitted, 3 years"),
    ("emp_construction_share", "Share of jobs in construction"),
)

CHECKLIST: tuple[dict[str, str], ...] = (
    {
        "id": "insurance",
        "title": "Insurance quote you can bind",
        "ask_who": "Ask the seller or listing broker. They send it to a commercial insurance broker.",
        "unlocks": "Whether you can insure the building, the storm deductible, and the real annual cost. Include five years of claims history.",
    },
    {
        "id": "rent_roll",
        "title": "Rent roll",
        "ask_who": "Ask the seller or listing broker.",
        "unlocks": "Who pays, who is empty, and which units use housing vouchers. Occupancy is not a census estimate.",
    },
    {
        "id": "t12",
        "title": "Last 12 months of books (T-12)",
        "ask_who": "Ask the seller or listing broker for income and expenses, line by line, for the last year.",
        "unlocks": "What the property actually earns and costs to run. Without this there is no price we can stand behind.",
    },
)

NEXT_DOCUMENTS = tuple(item["title"] for item in CHECKLIST)

WORTH_CHECKING: dict[str, str] = {
    "la_code_cycle": (
        "Ask the seller for the building permit. Which code year it was built under changes insurance. "
        "This is not a pass/fail by itself."
    ),
    "systems_past_life": "Ask the seller when the roof and HVAC were last replaced. Age alone is not a no.",
    "permitting_collapsed": "Little new apartment supply nearby.",
    "recent_deliveries_are_competition": "Recent new buildings nearby are the live competition, not future construction.",
    "construction_share_high": "A large share of local jobs is construction. That demand can fade when the jobs end.",
    "pep_recovery_not_growth": "Parish population recovered toward an old level. That is not the same as growth past it.",
    "affordability_no_headroom": "Typical nearby rents already take a large share of renter income. Rent growth may be limited.",
    "affordability_headroom": "Typical nearby rents sit below 30% of renter income.",
    "voucher_concentration_pattern": (
        "Rents look high versus local incomes. That often means vouchers, not that people cannot pay. Confirm on the rent roll."
    ),
    "flood_in_sfha": "The building is in a FEMA flood zone. Flood insurance is required with federally backed debt.",
    "flood_not_sfha": "The building is not in a FEMA flood zone.",
    "tract_scale": "This property is a large share of rental housing in its census tract. Nearby comps will be thin.",
    "lihtc_ceiling_above_market": "A new tax-credit building could charge more than today's market rent.",
    "lihtc_ceiling_near_market": "Market rent is already near the tax-credit cap, so a new tax-credit building is less likely to pencil.",
    "lihtc_sets_price": "Tax-credit apartments are a large share of nearby rentals and can set the price.",
    "emp_hhi_concentrated": "Local jobs are concentrated in one sector.",
    "basis_below_replacement": "The asking price per unit is well below replacement cost.",
    "nri_rating": "FEMA publishes a parish hazard rating for this location.",
    "price_to_assessed_ratio": "The asking price sits well above assessed value. That is a parish record, not a market cap rate.",
    "price_per_unit_vs_comps": "The ask per unit is above the 75th percentile of entered comps.",
    "tax_reassessment_exposure": "A Louisiana transfer can reassess taxes off the sale price. Confirm the millage on the parish roll.",
    "implied_cap_from_comps": "A comp with NOI implies a cap rate. It is not this deal's going-in cap.",
    "lura_recorded": "A land-use restriction is recorded. Rents are already restricted.",
    "nfip_high_outside_sfha": "NFIP claims run hot versus the state even outside the flood zone.",
    "hurricane_eal_code_era": "Hurricane expected loss plus the 2004-2008 Louisiana code window is a deal-stopper until insurance is quoted.",
    "hud_qct": "This tract is a Qualified Census Tract.",
    "hud_dda": "This location is a Difficult Development Area.",
    "lihtc_pipeline_3mi": "Tax-credit pipeline units are listed within three miles.",
    "subsidy_expiring_in_hold": "HUD multifamily contracts in the 3-mile ring expire during the hold. That is subsidy-roll risk, not a market no.",
    "comp_occupancy_gap": "Called comps occupy higher than the subject. That is the value-add occupancy thesis, not a market no.",
    "fema_disaster_count_high": "This parish has a high count of FEMA disaster declarations in OpenFEMA.",
    "noaa_storm_damage_high": "NOAA Storm Events property damage in this parish is material on a documented dollar threshold.",
}


@dataclass
class MemoView:
    decision: str
    ask: str | None
    cannot_buy: list[str]
    posture: str
    headline: str
    why: str
    findings: list[dict[str, str]]
    checklist: list[dict[str, str]]
    next_documents: list[str]
    worth_checking: list[dict[str, str]]
    engine_notes: list[str]
    snapshot: list[dict[str, Any]]
    risks: list[str]
    gaps: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "ask": self.ask,
            "cannot_buy": self.cannot_buy,
            "posture": self.posture,
            "headline": self.headline,
            "why": self.why,
            "findings": self.findings,
            "checklist": self.checklist,
            "next_documents": self.next_documents,
            "worth_checking": self.worth_checking,
            "engine_notes": self.engine_notes,
            "snapshot": self.snapshot,
            "risks": self.risks,
            "gaps": self.gaps,
        }


def build_memo(
    *,
    bag: FeatureBag,
    fired: list[Fired],
    asking_price: Decimal | None,
    blocking_unverified: list[str],
    adapter_runs: list[dict[str, Any]],
    gaps: list[str],
    mode: str | None = None,
    insurance_absent: bool = True,
    lura_recorded: bool | None = None,
    purchase_verified: bool = False,
) -> MemoView:
    _ = mode
    flood = any(item.rule_code == "flood_in_sfha" for item in fired)
    decision = "PASS" if flood else "WATCH"
    blockers = list(blocking_unverified)
    combined = _synthetic_findings(
        insurance_absent=insurance_absent,
        lura_recorded=lura_recorded,
        purchase_verified=purchase_verified,
    )
    combined.extend(
        {"severity": item.severity, "sentence": item.sentence, "rule_code": item.rule_code}
        for item in fired
    )
    combined.sort(key=lambda row: (SEVERITY_RANK.get(row["severity"], 9), row["rule_code"]))
    deduped: list[dict[str, str]] = []
    seen_codes: set[str] = set()
    for row in combined:
        if row["rule_code"] in seen_codes:
            continue
        seen_codes.add(row["rule_code"])
        deduped.append(row)
    combined = deduped
    findings = combined[:3]
    remaining = combined[3:]
    risks: list[str] = []
    for item in fired:
        if item.severity in {"CRITICAL", "HIGH"} and item.sentence not in risks:
            risks.append(item.sentence)
    if any(row["severity"] == "CRITICAL" for row in combined) or any(item.severity == "HIGH" for item in fired):
        posture = "ADVERSE"
    elif fired:
        posture = "MIXED"
    else:
        posture = "INCOMPLETE"
    gap_lines = list(gaps)
    for run in adapter_runs:
        if run.get("status") in {"BLOCKED_EXTERNAL", "FAILED"}:
            gap_lines.append(
                f"Adapter {run.get('adapter')} {run.get('status')}: {run.get('error') or 'unavailable'}"
            )
    ask = None
    if asking_price is not None:
        ask = str(asking_price.quantize(Decimal("1")))
    headline, why = _headline_why(decision=decision, blockers=blockers, ask=ask)
    worth_checking, engine_notes = _plain_notes(fired, remaining)
    return MemoView(
        decision=decision,
        ask=ask,
        cannot_buy=blockers,
        posture=posture,
        headline=headline,
        why=why,
        findings=findings,
        checklist=[dict(item) for item in CHECKLIST],
        next_documents=list(NEXT_DOCUMENTS),
        worth_checking=worth_checking,
        engine_notes=engine_notes,
        snapshot=_snapshot(bag),
        risks=risks,
        gaps=gap_lines,
    )


def _headline_why(*, decision: str, blockers: list[str], ask: str | None) -> tuple[str, str]:
    money = f"${int(ask):,}" if ask and ask.isdigit() else "the asking price"
    if blockers:
        return (
            "You cannot buy this yet.",
            f"We have the address, unit count, year built, and asking price. "
            f"We do not have the books: income and expenses. "
            f"We cannot say yes or no on {money}.",
        )
    if decision == "PASS":
        return (
            "Do not buy — the building is in a flood zone.",
            "Flood insurance is required with federally backed debt. Confirm on the flood certificate.",
        )
    return (
        "Still watching.",
        "The books are in. Market notes below are context, not a yes.",
    )


def _plain_notes(fired: list[Fired], remaining: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[str]]:
    notes: list[str] = []
    worth: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in remaining:
        code = row["rule_code"]
        if code in seen:
            continue
        seen.add(code)
        sentence = WORTH_CHECKING.get(code, row["sentence"])
        worth.append({"severity": row["severity"], "sentence": sentence, "rule_code": code})
    for item in fired:
        if item.rule_code in WORTH_CHECKING:
            continue
        notes.append(item.sentence)
    worth.sort(key=lambda row: (SEVERITY_RANK.get(row["severity"], 9), row["rule_code"]))
    return worth, notes


def _synthetic_findings(
    *,
    insurance_absent: bool,
    lura_recorded: bool | None,
    purchase_verified: bool,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if insurance_absent:
        rows.append(
            {
                "rule_code": "missing_insurance_quote",
                "severity": "CRITICAL",
                "sentence": "No bindable insurance quote is on file. That is the document that most changes this deal.",
            }
        )
    if lura_recorded is None:
        rows.append(
            {
                "rule_code": "lura_unknown",
                "severity": "CRITICAL",
                "sentence": "Land-use restriction (LURA) status is unknown. Confirm no recorded rent restriction before treating this as market-rate.",
            }
        )
    elif lura_recorded is True:
        rows.append(
            {
                "rule_code": "lura_recorded",
                "severity": "CRITICAL",
                "sentence": "A land-use restriction is recorded. Rents are already restricted; this is not the offering-memo asset.",
            }
        )
    if not purchase_verified:
        rows.append(
            {
                "rule_code": "unverified_purchase_price",
                "severity": "CRITICAL",
                "sentence": "The asking price is a seller assertion, not a verified purchase price. It becomes verified only with a signed LOI or PSA.",
            }
        )
    return rows


def _snapshot(bag: FeatureBag) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for metric, label in SNAPSHOT_METRICS:
        cells: dict[str, dict[str, str | None]] = {}
        for geo in SNAPSHOT_GEOS:
            obs = _obs_at(bag, metric, geo)
            if obs is None or obs.get("value") is None:
                cells[geo] = {"value": None, "title": None}
                continue
            cells[geo] = {
                "value": str(obs["value"]),
                "title": (
                    f"{obs.get('source_code')} {obs.get('retrieved_at')} {obs.get('retrieval_url')}"
                ),
            }
        rows.append({"metric": metric, "label": label, "cells": cells})
    return rows


def _obs_at(bag: FeatureBag, metric: str, geo: str) -> dict[str, Any] | None:
    if geo in {"1mi", "3mi", "5mi"}:
        return bag.row(metric, "ring", geo)
    if geo == "tract":
        return bag.row(metric, "tract", bag.tract)
    return bag.row(metric, "county", bag.county)
