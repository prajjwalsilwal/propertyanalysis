"""JSON/HTML views of an underwrite. Every number carries provenance status."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from deal_engine.underwrite.engine import UnderwriteResult
from deal_engine.underwrite.model import Deal
from deal_engine.underwrite.provenance import FieldValue


def field_view(field: FieldValue) -> dict[str, Any]:
    return {
        "value": field.value if not isinstance(field.value, Decimal) else str(field.value),
        "status": field.status.value,
        "source": field.source,
        "as_of": field.as_of.isoformat() if field.as_of else None,
        "entered_by": field.entered_by,
    }


def _chip(field: FieldValue) -> str:
    title = f"status={field.status.value} source={field.source or 'none'} as_of={field.as_of or 'none'}"
    note = ""
    if field.status.value == "ASSERTED_UNVERIFIED":
        note = " — you told us this, we did not check it"
        title = f"{title}{note}"
    return f'<span class="chip" title="{title}">{field.status.value}</span>'


def _num(label: str, value: object, title: str) -> str:
    return f'<p class="num" title="{title}">{label} {value}</p>'


def _decimal_rows(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{key: str(value) for key, value in row.items()} for row in rows]


def result_view(deal: Deal, result: UnderwriteResult) -> dict[str, Any]:
    return {
        "name": deal.name.value,
        "address": deal.address.value,
        "subject_address": deal.address.value,
        "units": deal.units.value,
        "purchase_price": str(deal.purchase_price.value),
        "price_per_unit": str(result.price_per_unit.quantize(Decimal("1"))),
        "mode": result.mode,
        "blocking_unverified": result.blocking_unverified,
        "recommendation": result.recommendation,
        "verified_count": result.verified_count,
        "verified_denominator": result.verified_denominator,
        "confidence_weight": str(result.confidence_weight),
        "max_supportable_price": None
        if result.max_supportable_price is None
        else str(result.max_supportable_price),
        "binding_constraint": result.binding_constraint,
        "conditional_on": result.conditional_on,
        "conditional_price_low": None
        if result.conditional_price_low is None
        else str(result.conditional_price_low),
        "conditional_price_high": None
        if result.conditional_price_high is None
        else str(result.conditional_price_high),
        "binding_constraint_low": result.binding_constraint_low,
        "binding_constraint_high": result.binding_constraint_high,
        "call_sentence": result.call_sentence,
        "noi_current": str(result.noi_current),
        "noi_stabilized": str(result.noi_stabilized),
        "entry_cap": str(result.entry_cap),
        "exit_cap": str(result.exit_cap),
        "ltv_on_price": str(result.ltv_on_price),
        "ltc_on_total_cost": str(result.ltc_on_total_cost),
        "ltv_on_stabilized_value": str(result.ltv_on_stabilized_value),
        "annual_debt_service": str(result.annual_debt_service),
        "debt_yield_current": str(result.debt_yield_current),
        "debt_yield_stabilized": str(result.debt_yield_stabilized),
        "dscr_min": str(result.dscr_min),
        "breakeven_occupancy": str(result.breakeven_occupancy),
        "breakeven_margin": str(result.breakeven_margin),
        "equity_required": str(result.equity_required),
        "levered_irr": str(result.levered_irr),
        "unlevered_irr": str(result.unlevered_irr),
        "equity_multiple": str(result.equity_multiple),
        "peak_equity": str(result.peak_equity),
        "coc": [str(value) for value in result.coc],
        "monthly": _decimal_rows(result.monthly),
        "annual": _decimal_rows(result.annual),
        "failures": result.failures,
        "warnings": result.warnings,
        "conflicts": result.conflicts,
        "gates": result.gates,
        "scorecard": result.scorecard,
        "scenarios": [
            {
                **row,
                "max_price": None if row.get("max_price") is None else str(row["max_price"]),
                "opex_scale": str(row["opex_scale"]) if row.get("opex_scale") is not None else None,
                "exit_cap": str(row["exit_cap"]) if row.get("exit_cap") is not None else None,
                "ltp": str(row["ltp"]) if row.get("ltp") is not None else None,
            }
            for row in result.scenarios
        ],
        "inputs": {
            "purchase_price": field_view(deal.purchase_price),
            "units": field_view(deal.units),
            "current_egi": field_view(deal.current_egi),
            "current_occupancy": field_view(deal.current_occupancy),
            "year_built": field_view(deal.year_built),
            "property_class": field_view(deal.property_class),
            "in_place_rent_2br": field_view(deal.in_place_rent_2br),
            "insurance_quote": {
                "carrier": deal.insurance_quote.carrier,
                "premium": None if deal.insurance_quote.premium is None else str(deal.insurance_quote.premium),
                "per_unit": None if deal.insurance_quote.per_unit is None else str(deal.insurance_quote.per_unit),
                "named_storm_deductible_pct": (
                    None
                    if deal.insurance_quote.named_storm_deductible_pct is None
                    else str(deal.insurance_quote.named_storm_deductible_pct)
                ),
                "rcv": None if deal.insurance_quote.rcv is None else str(deal.insurance_quote.rcv),
                "effective_date": (
                    None
                    if deal.insurance_quote.effective_date is None
                    else deal.insurance_quote.effective_date.isoformat()
                ),
                "quote_status": deal.insurance_quote.quote_status.value,
            },
        },
    }


def deal_html(deal: Deal, result: UnderwriteResult, *, deal_id: str) -> str:
    view = result_view(deal, result)
    blockers = ", ".join(view["blocking_unverified"]) or "(none)"
    fails = "".join(f"<li class='fail'>{item}</li>" for item in result.failures)
    conflicts = "".join(f"<li class='fail'>{item}</li>" for item in result.conflicts)
    gates = "".join(
        f"<li class='{'fail' if g['blocked'] else 'ok'}'>{g['gate']}: {g['answer']}</li>"
        for g in result.gates
    )
    derived = f"derived; confidence {view['recommendation']}"
    if result.mode == "INDICATIVE_ONLY":
        low = result.conditional_price_low
        high = result.conditional_price_high
        span = (
            f"Conditional ${low:,.0f}–${high:,.0f} "
            f"(low:{result.binding_constraint_low}, high:{result.binding_constraint_high})"
            if low is not None and high is not None
            else "Conditional range unavailable"
        )
        max_price = (
            f"<p class='indicative' title='{derived}'>INDICATIVE_ONLY — verify: {blockers}</p>"
            f"<p class='conditional' data-testid='conditional-price'>{span}</p>"
            f"<p class='call'>{result.call_sentence or ''}</p>"
        )
    else:
        max_price = f"<p class='max' title='{derived}'>{result.max_supportable_price}</p>"
    ppu = view["price_per_unit"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{view['name']} underwrite</title>
<style>
body {{ font-family: ui-sans-serif, system-ui; margin: 1rem; font-variant-numeric: tabular-nums; }}
h1 {{ font-size: 1.4rem; margin: 0 0 .25rem; }}
.addr {{ font-size: 1.1rem; font-weight: 600; }}
.stamp {{ border: 2px solid #111; padding: .5rem; margin: .75rem 0; font-weight: 600; }}
.indicative {{ font-size: 1.3rem; }}
.grid {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 1rem; }}
.num {{ text-align: right; }}
.fail {{ color: #9b1c1c; }}
.ok {{ color: #166534; }}
.chip {{ display: inline-block; font-size: .7rem; border: 1px solid #333; padding: 0 .3rem; margin-left: .3rem; }}
@media print {{
  .stamp {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  body {{ font-size: 11pt; }}
  button, form {{ display: none; }}
}}
</style>
</head>
<body>
<header>
  <h1>{view['name']}</h1>
  <div class="addr" data-testid="subject-address">{view['address']}</div>
  <div class="stamp" data-testid="confidence">{view['recommendation']}</div>
</header>
<section>
  <h2>Max supportable price</h2>
  {max_price}
  <p class="num" title="{deal.purchase_price.status.value}">Ask {view['purchase_price']} · {ppu} / unit</p>
  <form onsubmit="return applyPrice(event)">
    <input data-testid="purchase-price" id="purchase-price" name="purchase_price" value="{view['purchase_price']}"/>
    <button data-testid="apply-price" type="submit">Apply</button>
  </form>
</section>
<div class="grid">
  <section>
    <h2>Inputs</h2>
    <p title="{deal.purchase_price.status.value}">Purchase {field_view(deal.purchase_price)['value']}{_chip(deal.purchase_price)}</p>
    <p title="broker opinion — not verified data">Class {deal.property_class.value}{_chip(deal.property_class)} broker opinion — not verified data</p>
    <p title="{deal.current_egi.status.value}">EGI {deal.current_egi.value}{_chip(deal.current_egi)}</p>
    <p title="{deal.current_occupancy.status.value}">Occupancy {deal.current_occupancy.value}{_chip(deal.current_occupancy)}</p>
    <p title="{deal.in_place_rent_2br.status.value}">In-place 2BR {deal.in_place_rent_2br.value}{_chip(deal.in_place_rent_2br)}</p>
  </section>
  <section>
    <h2>Outputs</h2>
    {_num("Stabilized NOI", result.noi_stabilized, derived)}
    {_num("LTP", result.ltv_on_price, derived)}
    {_num("LTC", result.ltc_on_total_cost, derived)}
    {_num("LTV stab", result.ltv_on_stabilized_value, derived)}
    {_num("DSCR min", result.dscr_min, derived)}
    {_num("Break-even", str(result.breakeven_occupancy) + " margin " + str(result.breakeven_margin), derived)}
  </section>
  <section>
    <h2>Gates / conflicts</h2>
    <ul>{gates}{fails}{conflicts}</ul>
  </section>
</div>
<script>
async function applyPrice(ev) {{
  ev.preventDefault();
  const v = document.getElementById('purchase-price').value;
  await fetch('/v1/deals/{deal_id}', {{
    method: 'PATCH',
    headers: {{'content-type': 'application/json'}},
    body: JSON.stringify({{purchase_price: v}})
  }});
  location.reload();
}}
</script>
</body>
</html>
"""
