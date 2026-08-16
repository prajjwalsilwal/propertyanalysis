"""Every consumer-required metric must be claimed by adapters, derived, or parcel."""

from __future__ import annotations

import httpx
import pytest

from deal_engine.adapters import create_adapters
from deal_engine.adapters.contract import adapter_provides
from deal_engine.features.definitions import DERIVED_METRICS
from deal_engine.readout.memo import SNAPSHOT_METRICS
from deal_engine.readout.rules import RULES

# Chart metrics mirrored from web/src/pages/AnalysisPage.tsx
ANALYSIS_PAGE_CHART_METRICS: frozenset[str] = frozenset(
    {
        "acs_median_gross_rent",
        "acs_median_hh_income_renter",
        "affordable_rent_30pct_renter_median",
        "hud_fmr_2br",
        "fmr_2br",
        "lihtc_max_rent_2br_60",
        "pep_population",
        "bps_mf_units",
        "zori_index",
        "zhvi_index",
    }
)

PARCEL_MANUAL_METRICS: frozenset[str] = frozenset(
    {
        "assessed_value_total",
        "ask_ppu",
        "comp_ppu_p75",
        "current_tax_bill",
        "tax_bill_delta_at_ask",
        "implied_cap_from_comps",
        "price_to_assessed_ratio",
        "subject_rent_vs_comp_median",
        "comp_occupancy_median",
        "concession_prevalence",
        "units_expiring_within_5yr",
        "subsidized_units",
        "nfip_claims_per_100_policies",
        "lura_recorded",
    }
)


def _alias_codes(code: str) -> set[str]:
    aliases = {code}
    if code.startswith("hud_fmr_"):
        aliases.add("fmr_" + code.removeprefix("hud_fmr_"))
    elif code.startswith("fmr_"):
        aliases.add("hud_fmr_" + code.removeprefix("fmr_"))
    return aliases


def _required_metrics() -> set[str]:
    required: set[str] = set()
    for rule in RULES:
        required.update(rule.required)
    required.update(code for code, _label in SNAPSHOT_METRICS)
    required.update(ANALYSIS_PAGE_CHART_METRICS)
    return required


def _claimed_metrics(adapters: list) -> set[str]:
    claimed: set[str] = set(PARCEL_MANUAL_METRICS)
    claimed.update(m.code for m in DERIVED_METRICS)
    for adapter in adapters:
        claimed.update(code for code, _geo in adapter_provides(adapter))
    expanded = set(claimed)
    for code in list(claimed):
        expanded.update(_alias_codes(code))
    return expanded


@pytest.mark.asyncio
async def test_provides_cover_required_metrics() -> None:
    async with httpx.AsyncClient() as client:
        adapters = create_adapters(client)
        claimed = _claimed_metrics(adapters)
    required = _required_metrics()
    missing = sorted(code for code in required if not (_alias_codes(code) & claimed))
    assert missing == [], f"unclaimed required metrics: {missing}"
