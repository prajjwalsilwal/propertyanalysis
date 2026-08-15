"""Market-layer numbers become ESTIMATED defaults, never silent VERIFIED overrides."""

from __future__ import annotations

from decimal import Decimal

from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.market_defaults import apply_market_defaults
from deal_engine.underwrite.provenance import InputStatus


def test_market_defaults_tag_estimated_market_data() -> None:
    deal, warnings = apply_market_defaults(
        peppermill_deal(),
        {
            "lihtc_max_rent_2br_60": Decimal("950"),
            "acs_median_gross_rent": Decimal("800"),
            "affordable_rent_30pct_renter_median": Decimal("700"),
            "rent_to_income_gap": Decimal("0.05"),
            "bps_mf_units": Decimal("532"),
            "lihtc_units_per_100_renter_units": Decimal("4"),
            "flood_zone": "AE",
            "flood_sfha": True,
            "nri_score": Decimal("80"),
            "emp_hhi": Decimal("0.22"),
            "emp_lq_23": Decimal("1.4"),
            "emp_construction_share": Decimal("0.12"),
            "pep_population_cagr": Decimal("-0.01"),
            "net_migration_returns": Decimal("-200"),
            "proforma_rent_2br": Decimal("1100"),
        },
    )
    market_rows = [row for row in deal.scorecard if row.get("source") == "MARKET_DATA"]
    assert market_rows
    assert all(row.get("status") == InputStatus.ESTIMATED.value for row in market_rows)
    assert any("rent" in item.lower() or "RENT" in item for item in warnings)
