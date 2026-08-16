"""Hard-gate answers are derived from evidence, not free-form Yes/No claims."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from deal_engine.underwrite.model import Deal, QuoteStatus
from deal_engine.underwrite.provenance import InputStatus

GateAnswer = Literal["YES", "NO", "UNKNOWN"]


@dataclass(frozen=True)
class GateSpec:
    key: str
    requires_evidence: bool
    staleness_days: int
    evidence: Literal["insurance_quote", "gate_field"] = "gate_field"


# NO means "not a killer" and is only allowed when required evidence is present and fresh.
GATE_SPECS: dict[str, GateSpec] = {
    "fatal_environmental": GateSpec("fatal_environmental", True, 365),
    "title": GateSpec("title", True, 90),
    "uninsurable": GateSpec("uninsurable", True, 90, evidence="insurance_quote"),
    "structural": GateSpec("structural", True, 365),
    "crime": GateSpec("crime", True, 365),
    "uncommitted_demand": GateSpec("uncommitted_demand", True, 180),
    "employer_concentration": GateSpec("employer_concentration", True, 365),
    "rents_vs_new": GateSpec("rents_vs_new", True, 180),
    "utilities": GateSpec("utilities", True, 365),
    "mandate_miles": GateSpec("mandate_miles", True, 365),
    "other_fatal": GateSpec("other_fatal", True, 90),
}


def _normalize_claim(raw: Any) -> GateAnswer:
    text = str(raw or "").strip().upper()
    if text in {"Y", "YES", "TRUE", "1"}:
        return "YES"
    if text in {"N", "NO", "FALSE", "0"}:
        return "NO"
    return "UNKNOWN"


def _fresh(as_of: date | None, staleness_days: int, *, today: date) -> bool:
    if as_of is None:
        return False
    return as_of >= today - timedelta(days=staleness_days)


def evidence_present_and_fresh(deal: Deal, spec: GateSpec, *, today: date | None = None) -> bool:
    """True iff the gate's required artifact exists and is within staleness_days."""
    as_of_today = today or date.today()
    if not spec.requires_evidence:
        return True
    if spec.evidence == "insurance_quote":
        quote = deal.insurance_quote
        if quote.quote_status is not QuoteStatus.QUOTED:
            # Bindable quote may also live on the insurance OpEx line.
            line = next((ln for ln in deal.opex_line_items if ln.code == "insurance"), None)
            if line is None or line.quote_status is not QuoteStatus.QUOTED:
                return False
        return _fresh(quote.effective_date, spec.staleness_days, today=as_of_today)
    field = deal.hard_gate_answers.get(spec.key)
    if field is None:
        return False
    if field.status is not InputStatus.VERIFIED:
        return False
    return _fresh(field.as_of, spec.staleness_days, today=as_of_today)


def derive_gate(
    deal: Deal,
    key: str,
    claimed: Any,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Derive YES|NO|UNKNOWN. UNKNOWN and YES block; NO never blocks."""
    as_of_today = today or date.today()
    spec = GATE_SPECS.get(
        key,
        GateSpec(key=key, requires_evidence=True, staleness_days=90),
    )
    claim = _normalize_claim(claimed)
    if claim == "YES":
        return {"gate": key, "answer": "YES", "blocked": True}
    if claim == "NO":
        if evidence_present_and_fresh(deal, spec, today=as_of_today):
            return {"gate": key, "answer": "NO", "blocked": False}
        return {"gate": key, "answer": "UNKNOWN", "blocked": True}
    return {"gate": key, "answer": "UNKNOWN", "blocked": True}
