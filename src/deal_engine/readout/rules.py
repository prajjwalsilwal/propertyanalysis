"""Deterministic sentence bank. No model calls. Absent inputs become named gaps."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from deal_engine.constants import (
    COMP_OCCUPANCY_GAP_POINTS,
    DEFAULT_HOLD_YEARS,
    DEFAULT_SUBJECT_OCCUPANCY,
    FEMA_DISASTER_COUNT_HIGH,
    NOAA_DAMAGE_HIGH_USD,
)
from deal_engine.readout.features import FeatureBag
from deal_engine.readout.stats import significantly_different, wide_moe

WIDE_NOTE = " (wide margin of error — treat as directional)"


@dataclass(frozen=True)
class Rule:
    code: str
    section: str
    required: tuple[str, ...]
    predicate: Callable[..., bool]
    render: Callable[..., str]
    severity: str = "MEDIUM"


@dataclass
class Fired:
    rule_code: str
    section: str
    sentence: str
    severity: str
    cited_values: list[Decimal]
    metrics: tuple[str, ...]


def _pct_of_income(gap: Decimal, income: Decimal) -> Decimal:
    if income <= 0:
        return Decimal("0")
    rent = (income / Decimal("12")) * Decimal("0.30") + gap
    return (rent * Decimal("12") / income) * Decimal("100")


def _append_wide(bag: FeatureBag, metric: str, geo_type: str, geo_code: str, text: str) -> str:
    est = bag.get(metric, geo_type, geo_code)
    moe = bag.moe(metric, geo_type, geo_code)
    if est is not None and wide_moe(est, moe):
        return text + WIDE_NOTE
    return text


def _afford_no_headroom(bag: FeatureBag, **_: Any) -> bool:
    gap = bag.ring_get("rent_to_income_gap")
    return gap is not None and gap > 0


def _afford_no_headroom_text(bag: FeatureBag, **_: Any) -> str:
    gap = bag.ring_get("rent_to_income_gap") or Decimal("0")
    income = bag.ring_get("acs_median_hh_income_renter") or Decimal("1")
    pct = _pct_of_income(gap, income).quantize(Decimal("1"))
    text = (
        f"Renter households here pay about {pct}% of income on rent at the median. "
        "There is no headroom for rent growth above wage growth."
    )
    return _append_wide(bag, "rent_to_income_gap", "ring", bag.ring, text)


def _afford_headroom(bag: FeatureBag, **_: Any) -> bool:
    gap = bag.ring_get("rent_to_income_gap")
    return gap is not None and gap <= 0


def _afford_headroom_text(bag: FeatureBag, **_: Any) -> str:
    gap = bag.ring_get("rent_to_income_gap") or Decimal("0")
    amount = abs(gap).quantize(Decimal("1"))
    return (
        f"Rents sit below 30% of renter income. Roughly ${amount}/mo of headroom "
        "exists before affordability binds."
    )


def _voucher(bag: FeatureBag, **_: Any) -> bool:
    ring_rent = bag.ring_get("acs_median_gross_rent")
    county_rent = bag.county_get("acs_median_gross_rent")
    ring_inc = bag.ring_get("acs_median_hh_income_renter")
    county_inc = bag.county_get("acs_median_hh_income_renter")
    burden = bag.ring_get("rent_burden_gt50")
    if ring_rent is None or county_rent is None or ring_inc is None or county_inc is None or burden is None:
        return False
    if burden <= Decimal("0.40"):
        return False
    rent_sig = significantly_different(
        ring_rent, bag.moe("acs_median_gross_rent", "ring", bag.ring),
        county_rent, bag.moe("acs_median_gross_rent", "county", bag.county),
    )
    inc_sig = significantly_different(
        ring_inc, bag.moe("acs_median_hh_income_renter", "ring", bag.ring),
        county_inc, bag.moe("acs_median_hh_income_renter", "county", bag.county),
    )
    return ring_rent > county_rent and ring_inc < county_inc and rent_sig and inc_sig


def _voucher_text(bag: FeatureBag, **_: Any) -> str:
    burden = bag.ring_get("rent_burden_gt50") or Decimal("0")
    pct = (burden * Decimal("100")).quantize(Decimal("1"))
    return (
        "Rents here run above the parish median while renter incomes run below it, "
        f"and {pct}% of renter households pay more than half their income. That "
        "combination usually indicates housing-voucher concentration rather than "
        "private-pay distress: ACS measures gross rent against tenant income even "
        "when a subsidy pays most of it. If subsidized, revenue is more stable than "
        "the burden figure suggests. VERIFY against HUD Picture of Subsidized "
        "Households and the rent roll before underwriting either reading."
        + _hud_picture_clause(bag)
        + _chas_clause(bag)
    )


def _hud_picture_clause(bag: FeatureBag) -> str:
    units = bag.tract_get("subsidized_units")
    if units is None:
        units = bag.county_get("subsidized_units")
    vouchers = bag.tract_get("voucher_units")
    if units is None:
        return ""
    extra = f" HUD Picture records {units.quantize(Decimal('1'))} subsidized units"
    if vouchers is not None:
        extra += f" including {vouchers.quantize(Decimal('1'))} voucher units"
    return extra + " at this geography (confirming evidence, not a substitute for the rent roll)."


def _chas_clause(bag: FeatureBag) -> str:
    burden = bag.tract_get("chas_renter_eli_burden_gt30")
    if burden is None:
        return ""
    pct = (burden * Decimal("100")).quantize(Decimal("1"))
    return (
        f" CHAS 2018-2022 shows {pct}% of extremely low-income renter households in this tract "
        "pay more than 30% of income (corroboration, not an independent trigger)."
    )


def _lihtc_above(bag: FeatureBag, **_: Any) -> bool:
    ceiling = bag.county_get("lihtc_max_rent_2br_60")
    rent = bag.ring_get("acs_median_gross_rent")
    if ceiling is None or rent is None or rent == 0:
        return False
    return ceiling > rent * Decimal("1.10")


def _lihtc_above_text(bag: FeatureBag, **_: Any) -> str:
    ceiling = bag.county_get("lihtc_max_rent_2br_60") or Decimal("0")
    rent = bag.ring_get("acs_median_gross_rent") or Decimal("1")
    pct = ((ceiling / rent) - Decimal("1")) * Decimal("100")
    return (
        f"A new tax-credit building can legally charge ${ceiling.quantize(Decimal('0.1'))}, "
        f"{pct.quantize(Decimal('1'))}% above the current market rent of ${rent.quantize(Decimal('1'))}. "
        "Subsidized product could undercut nothing and still win on quality."
    )


def _lihtc_near(bag: FeatureBag, **_: Any) -> bool:
    ceiling = bag.county_get("lihtc_max_rent_2br_60")
    rent = bag.ring_get("acs_median_gross_rent")
    if ceiling is None or rent is None or rent == 0:
        return False
    return ceiling <= rent * Decimal("1.05")


def _lihtc_near_text(bag: FeatureBag, **_: Any) -> str:
    ceiling = bag.county_get("lihtc_max_rent_2br_60") or Decimal("0")
    rent = bag.ring_get("acs_median_gross_rent") or Decimal("1")
    pct = abs((rent / ceiling) - Decimal("1")) * Decimal("100") if ceiling else Decimal("0")
    return (
        f"Market rent of ${rent.quantize(Decimal('1'))} is within {pct.quantize(Decimal('1'))}% of the "
        f"tax-credit ceiling of ${ceiling.quantize(Decimal('0.1'))}. A new LIHTC deal has little rent "
        "advantage here and is less likely to pencil."
    )


def _lihtc_dense(bag: FeatureBag, **_: Any) -> bool:
    share = bag.ring_get("lihtc_units_per_100_renter_units")
    return share is not None and share > Decimal("25")


def _lihtc_dense_text(bag: FeatureBag, **_: Any) -> str:
    n = bag.ring_get("lihtc_units_per_100_renter_units") or Decimal("0")
    return (
        f"{n.quantize(Decimal('1'))} of every 100 renter units within {bag.ring} are tax-credit. "
        "Subsidized product sets the price in this submarket."
    )


def _permitting_drop(bag: FeatureBag, **_: Any) -> bool:
    rows = sorted(bag.series("bps_mf_units", "county", bag.county), key=lambda r: str(r.get("vintage")))
    if len(rows) < 2:
        return False
    latest = Decimal(str(rows[-1]["value"]))
    prior = [Decimal(str(r["value"])) for r in rows[:-1]]
    avg = sum(prior, Decimal("0")) / Decimal(len(prior))
    return avg > 0 and latest < Decimal("0.25") * avg


def _permitting_drop_text(bag: FeatureBag, **_: Any) -> str:
    rows = sorted(bag.series("bps_mf_units", "county", bag.county), key=lambda r: str(r.get("vintage")))
    latest = Decimal(str(rows[-1]["value"]))
    year = rows[-1].get("vintage")
    return f"Permitting fell to {latest.quantize(Decimal('1'))} units in {year}. Near-term new supply risk is low."


def _t36_share(bag: FeatureBag, **_: Any) -> bool:
    t36 = bag.county_get("bps_mf_units_t36m")
    stock = bag.county_get("acs_renter_occupied")
    if t36 is None or stock is None or stock == 0:
        return False
    return t36 / stock > Decimal("0.03")


def _t36_share_text(bag: FeatureBag, **_: Any) -> str:
    t36 = bag.county_get("bps_mf_units_t36m") or Decimal("0")
    stock = bag.county_get("acs_renter_occupied") or Decimal("1")
    pct = (t36 / stock * Decimal("100")).quantize(Decimal("0.1"))
    return (
        f"{pct}% of the renter stock was permitted in 36 months. Recent deliveries are "
        "your live competition, not future construction."
    )


def _construction(bag: FeatureBag, **_: Any) -> bool:
    share = bag.county_get("emp_construction_share")
    return share is not None and share > Decimal("0.08")


def _construction_text(bag: FeatureBag, **_: Any) -> str:
    share = bag.county_get("emp_construction_share") or Decimal("0")
    pct = (share * Decimal("100")).quantize(Decimal("1"))
    return (
        f"Construction is {pct}% of employment. Construction jobs end. Separate "
        "permanent from transient demand before assuming this holds."
    )


def _scale(bag: FeatureBag, *, deal_units: int | None = None, **_: Any) -> bool:
    stock = bag.tract_get("acs_renter_occupied")
    if deal_units is None or stock is None or stock == 0:
        return False
    return Decimal(deal_units) / stock > Decimal("0.10")


def _scale_text(bag: FeatureBag, *, deal_units: int | None = None, **_: Any) -> str:
    stock = bag.tract_get("acs_renter_occupied") or Decimal("1")
    pct = (Decimal(deal_units or 0) / stock * Decimal("100")).quantize(Decimal("1"))
    return (
        f"This property is {pct}% of the renter-occupied housing in its census tract. "
        "Its own performance materially moves the statistics used to evaluate it, and "
        "comparable nearby inventory is thin."
    )


def _flood_dry(bag: FeatureBag, **_: Any) -> bool:
    for row in bag.rows:
        if row.get("metric_code") == "flood_sfha" and str(row.get("value")) == "F":
            return True
    return False


def _flood_dry_text(bag: FeatureBag, **_: Any) -> str:
    return "Not in a FEMA special flood hazard area."


def _flood_wet(bag: FeatureBag, **_: Any) -> bool:
    for row in bag.rows:
        if row.get("metric_code") == "flood_sfha" and str(row.get("value")) == "T":
            return True
    return False


def _flood_wet_text(bag: FeatureBag, **_: Any) -> str:
    return "In a special flood hazard area. Flood insurance is mandatory with federally backed debt."


def _nri(bag: FeatureBag, **_: Any) -> bool:
    return bag.text("nri_rating", "county", bag.county) is not None


def _nri_text(bag: FeatureBag, **_: Any) -> str:
    rating = bag.text("nri_rating", "county", bag.county) or "unknown"
    return f"FEMA composite hazard rating: {rating}."


def _la_code_cycle(bag: FeatureBag, *, year_built: int | None = None, **_: Any) -> bool:
    if year_built is None:
        return False
    return 2004 <= year_built <= 2008 and bag.state == "LA"


def _la_code_cycle_text(bag: FeatureBag, *, year_built: int | None = None, **kwargs: Any) -> str:
    _ = bag
    _ = kwargs
    return (
        f"Built {year_built}, during Louisiana's phased adoption of the State Uniform "
        "Construction Code. Which code cycle the permit was issued under materially "
        "affects insurability. Confirm from the permit record."
    )


def _pep_recovery(bag: FeatureBag, **_: Any) -> bool:
    rows = sorted(bag.series("pep_population", "county", bag.county), key=lambda r: str(r.get("vintage")))
    values = [Decimal(str(r["value"])) for r in rows if r.get("value") is not None]
    if len(values) < 4:
        return False
    trough_i = min(range(len(values)), key=lambda i: values[i])
    if trough_i == 0 or trough_i > len(values) - 3:
        return False
    declined = values[0] > values[trough_i]
    recovered = values[trough_i] < values[trough_i + 1] < values[trough_i + 2]
    return declined and recovered


def _pep_recovery_text(bag: FeatureBag, **_: Any) -> str:
    rows = sorted(bag.series("pep_population", "county", bag.county), key=lambda r: str(r.get("vintage")))
    values = [Decimal(str(r["value"])) for r in rows if r.get("value") is not None]
    trough_i = min(range(len(values)), key=lambda i: values[i])
    a = values[0].quantize(Decimal("1"))
    b = values[trough_i].quantize(Decimal("1"))
    c = values[-1].quantize(Decimal("1"))
    n = len(values) - 1 - trough_i
    return (
        f"Population fell from {a} to {b}, then recovered to {c} over {n} years. This "
        "is recovery toward a prior baseline, not growth past it. Underwrite the "
        "recovery as finite."
    )


def _hhi(bag: FeatureBag, **_: Any) -> bool:
    hhi = bag.county_get("emp_hhi")
    peer = bag.county_get("emp_hhi_peer_75th")
    if hhi is None or peer is None:
        return False
    return hhi > peer


def _hhi_text(bag: FeatureBag, **_: Any) -> str:
    sector = bag.text("emp_top_sector", "county", bag.county) or "the largest sector"
    share = bag.county_get("emp_top_sector_share") or Decimal("0")
    pct = (share * Decimal("100")).quantize(Decimal("1"))
    return f"Employment is concentrated in {sector} ({pct}%)."


def _basis(bag: FeatureBag, *, deal_units: int | None = None, asking_price: Decimal | None = None, **_: Any) -> bool:
    repl = bag.county_get("regional_replacement_cost_per_unit")
    if deal_units is None or asking_price is None or repl is None or deal_units == 0:
        return False
    ppu = asking_price / Decimal(deal_units)
    return ppu < Decimal("0.5") * repl


def _basis_text(bag: FeatureBag, *, deal_units: int | None = None, asking_price: Decimal | None = None, **_: Any) -> str:
    repl = bag.county_get("regional_replacement_cost_per_unit") or Decimal("1")
    ppu = (asking_price or Decimal("0")) / Decimal(deal_units or 1)
    pct = (ppu / repl * Decimal("100")).quantize(Decimal("1"))
    return (
        f"At ${ppu.quantize(Decimal('1'))}/unit the basis is roughly {pct}% of replacement cost. "
        "Downside is bounded by something other than the pro forma."
    )


def _roof(bag: FeatureBag, *, year_built: int | None = None, **_: Any) -> bool:
    from deal_engine.constants import BUILD_EPOCH
    from deal_engine.underwrite.policy import load_thresholds

    past = bag.tract_get("years_past_typical_roof_life")
    if past is None and year_built is not None:
        life = Decimal(str(load_thresholds()["property_condition"]["typical_roof_life_years"]))
        past = Decimal(BUILD_EPOCH.year - year_built) - life
    last_present = any(
        str(r.get("metric_code")) == "last_major_capex_year" and r.get("value") is not None for r in bag.rows
    )
    return past is not None and past > 0 and not last_present


def _roof_text(bag: FeatureBag, *, year_built: int | None = None, **_: Any) -> str:
    from deal_engine.constants import BUILD_EPOCH

    age = (BUILD_EPOCH.year - year_built) if year_built else "?"
    return (
        f"The building is {age} years old and no roof or HVAC replacement history is "
        "documented. Original systems at this age are at or past end of life."
    )


def _nfip_outside_sfha(bag: FeatureBag, **_: Any) -> bool:
    flood = bag.text("flood_sfha", "block", bag.block if hasattr(bag, "block") else "x")
    if flood is None:
        flood = next(
            (str(row.get("value")) for row in bag.rows if row.get("metric_code") == "flood_sfha"),
            None,
        )
    if flood in {"T", "true", "1"}:
        return False
    county = bag.county_get("nfip_claims_per_100_policies")
    state = bag.get("nfip_claims_per_100_policies", "state", bag.state)
    if county is None or state is None:
        return False
    return county > state


def _nfip_outside_sfha_text(bag: FeatureBag, **_: Any) -> str:
    county = bag.county_get("nfip_claims_per_100_policies") or Decimal("0")
    state = bag.get("nfip_claims_per_100_policies", "state", bag.state) or Decimal("0")
    return (
        f"NFIP claims per 100 policies are {county} here versus {state} statewide, "
        "and the building is outside the SFHA. Flood history is still material."
    )


def _hurricane_eal_era(bag: FeatureBag, *, year_built: int | None = None, **_: Any) -> bool:
    eal = bag.county_get("nri_hurricane_eal")
    if eal is None or year_built is None:
        return False
    return eal > 0 and 2004 <= year_built <= 2008 and bag.state == "LA"


def _hurricane_eal_era_text(bag: FeatureBag, *, year_built: int | None = None, **_: Any) -> str:
    eal = bag.county_get("nri_hurricane_eal") or Decimal("0")
    return (
        f"Built {year_built} in Louisiana during the 2004-2008 code-cycle window, "
        f"with FEMA hurricane expected annual loss ${eal.quantize(Decimal('1')):,.0f}. "
        "That combination is a deal-stopper until a bindable named-storm quote exists."
    )


def _qct(bag: FeatureBag, **_: Any) -> bool:
    flag = bag.tract_get("hud_qct")
    return flag is not None and flag == Decimal("1")


def _qct_text(bag: FeatureBag, **_: Any) -> str:
    return "This census tract is a HUD Qualified Census Tract. Basis boost and tax-credit competition apply."


def _dda(bag: FeatureBag, **_: Any) -> bool:
    flag = bag.tract_get("hud_dda") or bag.county_get("hud_dda")
    return flag is not None and flag == Decimal("1")


def _dda_text(bag: FeatureBag, **_: Any) -> str:
    return "This location is a HUD Difficult Development Area. Basis boost and tax-credit competition apply."


def _pipeline_3mi(bag: FeatureBag, **_: Any) -> bool:
    units = bag.get("lihtc_pipeline_units_3mi", "ring", "3mi")
    return units is not None and units > 0


def _pipeline_3mi_text(bag: FeatureBag, **_: Any) -> str:
    units = bag.get("lihtc_pipeline_units_3mi", "ring", "3mi") or Decimal("0")
    return f"{units.quantize(Decimal('1'))} tax-credit pipeline units are listed within 3 miles."


def _price_to_assessed(bag: FeatureBag, *, asking_price: Decimal | None = None, **_: Any) -> bool:
    assessed = bag.parcel_get("assessed_value_total")
    if asking_price is None or assessed is None or assessed <= 0:
        return False
    return asking_price > assessed * Decimal("1.40")


def _price_to_assessed_text(bag: FeatureBag, *, asking_price: Decimal | None = None, **_: Any) -> str:
    assessed = bag.parcel_get("assessed_value_total") or Decimal("0")
    ask = asking_price or Decimal("0")
    ratio = (ask / assessed).quantize(Decimal("0.01")) if assessed else Decimal("0")
    return (
        f"The asking price is {ratio} times the assessed value. "
        "That gap is large enough to matter for transfer reassessment and for what the parish thinks the land is worth."
    )


def _price_vs_comps(bag: FeatureBag, *, asking_price: Decimal | None = None, **_: Any) -> bool:
    ask_ppu = bag.parcel_get("ask_ppu")
    p75 = bag.parcel_get("comp_ppu_p75")
    if ask_ppu is None or p75 is None:
        return False
    return ask_ppu > p75


def _price_vs_comps_text(bag: FeatureBag, **_: Any) -> str:
    ask_ppu = bag.parcel_get("ask_ppu") or Decimal("0")
    p75 = bag.parcel_get("comp_ppu_p75") or Decimal("0")
    return (
        f"Ask is ${ask_ppu.quantize(Decimal('1'))}/unit versus a 75th-percentile comp of "
        f"${p75.quantize(Decimal('1'))}/unit. The ask is above entered comps."
    )


def _tax_reassessment(bag: FeatureBag, **_: Any) -> bool:
    delta = bag.parcel_get("tax_bill_delta_at_ask")
    current = bag.parcel_get("current_tax_bill")
    if delta is None or current is None or current <= 0:
        return False
    return delta > max(Decimal("5000"), current * Decimal("0.20"))


def _tax_reassessment_text(bag: FeatureBag, **_: Any) -> str:
    current = bag.parcel_get("current_tax_bill") or Decimal("0")
    estimated = bag.parcel_get("estimated_tax_bill_at_ask") or Decimal("0")
    delta = bag.parcel_get("tax_bill_delta_at_ask") or Decimal("0")
    return (
        f"Louisiana transfer reassessment: current tax bill ${current.quantize(Decimal('1'))}, "
        f"estimated at the ask ${estimated.quantize(Decimal('1'))} "
        f"(delta ${delta.quantize(Decimal('1'))}). Millage is the current bill divided by assessed value; "
        "no unpublished parish millage was invented."
    )


def _lura_true(bag: FeatureBag, **_: Any) -> bool:
    raw = bag.parcel_text("lura_recorded")
    if raw is None:
        return False
    return raw.strip().lower() in {"true", "t", "1", "yes", "y"}


def _lura_true_text(bag: FeatureBag, **_: Any) -> str:
    ref = bag.parcel_text("lura_document_ref") or "no document reference entered"
    return (
        f"A land-use restriction is recorded ({ref}). Rents are already restricted; "
        "this is not the offering-memo asset."
    )


def _implied_cap(bag: FeatureBag, **_: Any) -> bool:
    return bag.parcel_get("implied_cap_from_comps") is not None


def _implied_cap_text(bag: FeatureBag, **_: Any) -> str:
    cap = bag.parcel_get("implied_cap_from_comps") or Decimal("0")
    pct = (cap * Decimal("100")).quantize(Decimal("0.1"))
    return f"An entered comp with NOI implies a {pct}% cap rate. That is not a going-in cap on this deal."


def _named_ring_or_tract(bag: FeatureBag, metric: str) -> tuple[str, str, str, Decimal] | None:
    """Prefer the 1-mile ring; else the subject tract. Never silently use county."""
    ring_val = bag.ring_get(metric)
    if ring_val is not None:
        return ("1-mile ring", "ring", bag.ring, ring_val)
    tract_val = bag.tract_get(metric)
    if tract_val is not None:
        return (f"census tract {bag.tract}", "tract", bag.tract, tract_val)
    return None


def _fact_renter_income(bag: FeatureBag, **_: Any) -> bool:
    return _named_ring_or_tract(bag, "acs_median_hh_income_renter") is not None


def _fact_renter_income_text(bag: FeatureBag, **_: Any) -> str:
    named = _named_ring_or_tract(bag, "acs_median_hh_income_renter")
    assert named is not None
    label, _geo_type, _geo_code, value = named
    return f"Renter median household income at the {label} is ${value.quantize(Decimal('1')):,.0f}."


def _fact_renter_stock(bag: FeatureBag, **_: Any) -> bool:
    return _named_ring_or_tract(bag, "acs_renter_occupied") is not None


def _fact_renter_stock_text(bag: FeatureBag, **_: Any) -> str:
    named = _named_ring_or_tract(bag, "acs_renter_occupied")
    assert named is not None
    label, _geo_type, _geo_code, value = named
    return f"{value.quantize(Decimal('1')):,.0f} renter-occupied households at the {label}."


def _fact_rent_burden(bag: FeatureBag, **_: Any) -> bool:
    return _named_ring_or_tract(bag, "rent_burden_gt30") is not None


def _fact_rent_burden_text(bag: FeatureBag, **_: Any) -> str:
    named = _named_ring_or_tract(bag, "rent_burden_gt30")
    assert named is not None
    label, _geo_type, _geo_code, value = named
    pct = (value * Decimal("100")).quantize(Decimal("1"))
    return f"{pct}% of renter households at the {label} pay more than 30% of income on rent."


def _fact_rent_vs_affordability(bag: FeatureBag, **_: Any) -> bool:
    rent = _named_ring_or_tract(bag, "acs_median_gross_rent")
    income = _named_ring_or_tract(bag, "acs_median_hh_income_renter")
    if rent is None or income is None:
        return False
    if rent[1] != income[1] or rent[2] != income[2]:
        return False
    return bag.get("rent_to_income_gap", rent[1], rent[2]) is None


def _fact_rent_vs_affordability_text(bag: FeatureBag, **_: Any) -> str:
    rent = _named_ring_or_tract(bag, "acs_median_gross_rent")
    income = _named_ring_or_tract(bag, "acs_median_hh_income_renter")
    assert rent is not None and income is not None
    label, _geo_type, _geo_code, rent_val = rent
    afford = ((income[3] / Decimal("12")) * Decimal("0.30")).quantize(Decimal("1"))
    text = (
        f"Median gross rent at the {label} is ${rent_val.quantize(Decimal('1')):,.0f}/mo "
        f"versus ${afford:,.0f}/mo at 30% of renter income"
    )
    fmr = bag.county_get("hud_fmr_2br")
    if fmr is not None:
        text += f"; county FMR 2BR is ${fmr.quantize(Decimal('1')):,.0f}"
    return text + "."


def _occupancy_points(raw: Decimal | None) -> Decimal | None:
    if raw is None:
        return None
    if raw <= 1:
        return raw * Decimal("100")
    return raw


def _subsidy_expiring(
    bag: FeatureBag,
    *,
    hold_years: int | None = None,
    **_: Any,
) -> bool:
    units = bag.get("units_expiring_within_5yr", "ring", "3mi")
    if units is None:
        units = bag.tract_get("units_expiring_within_5yr")
    if units is None or units <= 0:
        return False
    years = hold_years if hold_years is not None else DEFAULT_HOLD_YEARS
    row = bag.row("units_expiring_within_5yr", "ring", "3mi") or bag.row(
        "units_expiring_within_5yr", "tract", bag.tract
    )
    earliest = _earliest_expiration(row)
    try:
        horizon = date.today().replace(year=date.today().year + years)
    except ValueError:
        horizon = date(date.today().year + years, 12, 31)
    if earliest is None:
        return years >= DEFAULT_HOLD_YEARS
    return earliest <= horizon


def _earliest_expiration(row: dict[str, Any] | None) -> date | None:
    if row is None:
        return None
    raw = row.get("value_text") or ""
    try:
        payload = json.loads(str(raw))
    except json.JSONDecodeError:
        return None
    iso = payload.get("earliest_expiration") if isinstance(payload, dict) else None
    if not iso:
        return None
    try:
        return date.fromisoformat(str(iso)[:10])
    except ValueError:
        return None


def _subsidy_expiring_text(
    bag: FeatureBag,
    *,
    hold_years: int | None = None,
    **_: Any,
) -> str:
    units = bag.get("units_expiring_within_5yr", "ring", "3mi") or bag.tract_get("units_expiring_within_5yr") or Decimal("0")
    years = hold_years if hold_years is not None else DEFAULT_HOLD_YEARS
    return (
        f"{units.quantize(Decimal('1'))} HUD multifamily assisted units in the 3-mile ring have "
        f"contracts expiring within the {years}-year hold. That is a subsidy-roll risk, not a market no."
    )


def _comp_occupancy_gap(
    bag: FeatureBag,
    *,
    current_occupancy: Decimal | None = None,
    **_: Any,
) -> bool:
    median = bag.parcel_get("comp_occupancy_median")
    subject = _occupancy_points(
        current_occupancy if current_occupancy is not None else Decimal(DEFAULT_SUBJECT_OCCUPANCY)
    )
    comp = _occupancy_points(median)
    if subject is None or comp is None:
        return False
    return (comp - subject) > Decimal(COMP_OCCUPANCY_GAP_POINTS)


def _comp_occupancy_gap_text(
    bag: FeatureBag,
    *,
    current_occupancy: Decimal | None = None,
    **_: Any,
) -> str:
    median = _occupancy_points(bag.parcel_get("comp_occupancy_median")) or Decimal("0")
    subject = _occupancy_points(
        current_occupancy if current_occupancy is not None else Decimal(DEFAULT_SUBJECT_OCCUPANCY)
    ) or Decimal("0")
    gap = (median - subject).quantize(Decimal("1"))
    return (
        f"Called rent comps occupy at {median.quantize(Decimal('1'))}% versus the subject's "
        f"{subject.quantize(Decimal('1'))}% ({gap} points). That is the value-add occupancy thesis, not a market no."
    )


def _fema_disaster_high(bag: FeatureBag, **_: Any) -> bool:
    count = bag.county_get("fema_disaster_count")
    return count is not None and count >= Decimal(FEMA_DISASTER_COUNT_HIGH)


def _fema_disaster_high_text(bag: FeatureBag, **_: Any) -> str:
    count = bag.county_get("fema_disaster_count") or Decimal("0")
    return (
        f"OpenFEMA lists {count.quantize(Decimal('1'))} disaster declarations for this parish "
        f"(threshold {FEMA_DISASTER_COUNT_HIGH}, not a US-median comparison)."
    )


def _noaa_damage_high(bag: FeatureBag, **_: Any) -> bool:
    damage = bag.county_get("noaa_damage_property_usd")
    return damage is not None and damage >= Decimal(NOAA_DAMAGE_HIGH_USD)


def _noaa_damage_high_text(bag: FeatureBag, **_: Any) -> str:
    damage = bag.county_get("noaa_damage_property_usd") or Decimal("0")
    return (
        f"NOAA Storm Events property damage in this parish over 20 years is "
        f"${damage.quantize(Decimal('1')):,.0f} (threshold ${NOAA_DAMAGE_HIGH_USD:,}, not a US-median comparison)."
    )


RULES: tuple[Rule, ...] = (
    Rule("affordability_no_headroom", "4", ("rent_to_income_gap", "acs_median_hh_income_renter"), _afford_no_headroom, _afford_no_headroom_text, "HIGH"),
    Rule("affordability_headroom", "4", ("rent_to_income_gap",), _afford_headroom, _afford_headroom_text),
    Rule(
        "voucher_concentration_pattern",
        "4",
        (
            "acs_median_gross_rent",
            "acs_median_hh_income_renter",
            "rent_burden_gt50",
        ),
        _voucher,
        _voucher_text,
        "HIGH",
    ),
    Rule("lihtc_ceiling_above_market", "5", ("lihtc_max_rent_2br_60", "acs_median_gross_rent"), _lihtc_above, _lihtc_above_text),
    Rule("lihtc_ceiling_near_market", "5", ("lihtc_max_rent_2br_60", "acs_median_gross_rent"), _lihtc_near, _lihtc_near_text),
    Rule("lihtc_sets_price", "5", ("lihtc_units_per_100_renter_units",), _lihtc_dense, _lihtc_dense_text),
    Rule("permitting_collapsed", "5", ("bps_mf_units",), _permitting_drop, _permitting_drop_text),
    Rule("recent_deliveries_are_competition", "5", ("bps_mf_units_t36m", "acs_renter_occupied"), _t36_share, _t36_share_text),
    Rule("construction_share_high", "6", ("emp_construction_share",), _construction, _construction_text),
    Rule("tract_scale", "1", ("acs_renter_occupied",), _scale, _scale_text),
    Rule("flood_not_sfha", "2", ("flood_sfha",), _flood_dry, _flood_dry_text),
    Rule("flood_in_sfha", "2", ("flood_sfha",), _flood_wet, _flood_wet_text, "CRITICAL"),
    Rule("nri_rating", "2", ("nri_rating",), _nri, _nri_text),
    Rule("la_code_cycle", "7", (), _la_code_cycle, _la_code_cycle_text, "HIGH"),
    Rule("pep_recovery_not_growth", "6", ("pep_population",), _pep_recovery, _pep_recovery_text),
    Rule("emp_hhi_concentrated", "6", ("emp_hhi", "emp_hhi_peer_75th"), _hhi, _hhi_text),
    Rule(
        "basis_below_replacement",
        "1",
        ("regional_replacement_cost_per_unit",),
        _basis,
        _basis_text,
    ),
    Rule("systems_past_life", "7", (), _roof, _roof_text, "HIGH"),
    Rule("fact_renter_income", "3", ("acs_median_hh_income_renter",), _fact_renter_income, _fact_renter_income_text, "INFO"),
    Rule("fact_renter_stock", "3", ("acs_renter_occupied",), _fact_renter_stock, _fact_renter_stock_text, "INFO"),
    Rule("fact_rent_burden_gt30", "3", ("rent_burden_gt30",), _fact_rent_burden, _fact_rent_burden_text, "INFO"),
    Rule(
        "fact_rent_vs_affordability",
        "4",
        ("acs_median_gross_rent", "acs_median_hh_income_renter"),
        _fact_rent_vs_affordability,
        _fact_rent_vs_affordability_text,
        "INFO",
    ),
    Rule(
        "price_to_assessed_ratio",
        "1",
        ("assessed_value_total",),
        _price_to_assessed,
        _price_to_assessed_text,
        "HIGH",
    ),
    Rule(
        "price_per_unit_vs_comps",
        "1",
        ("ask_ppu", "comp_ppu_p75"),
        _price_vs_comps,
        _price_vs_comps_text,
        "HIGH",
    ),
    Rule(
        "tax_reassessment_exposure",
        "1",
        ("current_tax_bill", "tax_bill_delta_at_ask"),
        _tax_reassessment,
        _tax_reassessment_text,
        "HIGH",
    ),
    Rule(
        "implied_cap_from_comps",
        "1",
        ("implied_cap_from_comps",),
        _implied_cap,
        _implied_cap_text,
        "INFO",
    ),
    Rule("lura_recorded", "1", ("lura_recorded",), _lura_true, _lura_true_text, "CRITICAL"),
    Rule(
        "nfip_high_outside_sfha",
        "2",
        ("nfip_claims_per_100_policies",),
        _nfip_outside_sfha,
        _nfip_outside_sfha_text,
        "HIGH",
    ),
    Rule(
        "hurricane_eal_code_era",
        "2",
        ("nri_hurricane_eal",),
        _hurricane_eal_era,
        _hurricane_eal_era_text,
        "CRITICAL",
    ),
    Rule("hud_qct", "5", ("hud_qct",), _qct, _qct_text, "HIGH"),
    Rule("hud_dda", "5", ("hud_dda",), _dda, _dda_text, "HIGH"),
    Rule(
        "lihtc_pipeline_3mi",
        "5",
        ("lihtc_pipeline_units_3mi",),
        _pipeline_3mi,
        _pipeline_3mi_text,
        "HIGH",
    ),
    Rule(
        "subsidy_expiring_in_hold",
        "5",
        ("units_expiring_within_5yr",),
        _subsidy_expiring,
        _subsidy_expiring_text,
        "HIGH",
    ),
    Rule(
        "comp_occupancy_gap",
        "5",
        ("comp_occupancy_median",),
        _comp_occupancy_gap,
        _comp_occupancy_gap_text,
        "HIGH",
    ),
    Rule(
        "fema_disaster_count_high",
        "2",
        ("fema_disaster_count",),
        _fema_disaster_high,
        _fema_disaster_high_text,
        "HIGH",
    ),
    Rule(
        "noaa_storm_damage_high",
        "2",
        ("noaa_damage_property_usd",),
        _noaa_damage_high,
        _noaa_damage_high_text,
        "HIGH",
    ),
)


def fire_rules(
    bag: FeatureBag,
    *,
    deal_units: int | None = None,
    year_built: int | None = None,
    asking_price: Decimal | None = None,
    hold_years: int | None = None,
    current_occupancy: Decimal | None = None,
    in_place_rent_2br: Decimal | None = None,
) -> list[Fired]:
    _ = in_place_rent_2br
    ctx = {
        "deal_units": deal_units,
        "year_built": year_built,
        "asking_price": asking_price,
        "hold_years": hold_years,
        "current_occupancy": current_occupancy,
        "in_place_rent_2br": in_place_rent_2br,
    }
    out: list[Fired] = []
    for rule in RULES:
        missing = [m for m in rule.required if not _present(bag, m)]
        if missing:
            continue
        if not rule.predicate(bag, **ctx):
            continue
        sentence = rule.render(bag, **ctx)
        cited = _cite(sentence, bag)
        out.append(
            Fired(
                rule_code=rule.code,
                section=rule.section,
                sentence=sentence,
                severity=rule.severity,
                cited_values=cited,
                metrics=rule.required,
            )
        )
    return out


def gaps_for(bag: FeatureBag) -> list[str]:
    names: list[str] = []
    for rule in RULES:
        missing = [m for m in rule.required if not _present(bag, m)]
        if missing:
            names.extend(missing)
    return sorted(set(names))


def _present(bag: FeatureBag, metric: str) -> bool:
    return any(str(row.get("metric_code")) == metric and row.get("value") is not None for row in bag.rows)


def _cite(sentence: str, bag: FeatureBag) -> list[Decimal]:
    found: list[Decimal] = []
    for row in bag.rows:
        if row.get("value") is None:
            continue
        raw = str(row["value"])
        try:
            amount = Decimal(raw)
        except Exception:
            continue
        if raw in sentence:
            found.append(amount)
    return found
