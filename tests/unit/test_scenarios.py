"""Five-scenario max-price grid. Peppermill stays INDICATIVE_ONLY (P1)."""

from __future__ import annotations

from tests.fixtures.peppermill_deal import peppermill_deal

from deal_engine.underwrite.solver import scenario_grid


def test_scenario_grid_has_five_named_rows_and_peppermill_is_indicative() -> None:
    rows = scenario_grid(peppermill_deal(justified_opex=True, loan_type="BANK"))
    assert [row["name"] for row in rows] == [
        "Submitted",
        "Reconciled",
        "Base",
        "Conservative",
        "Stress",
    ]
    assert all(row["mode"] == "INDICATIVE_ONLY" for row in rows)
    assert all(row.get("max_price") is not None for row in rows)
    assert all(row.get("conditional_on") == ["current_egi", "opex_line_items", "current_occupancy"] for row in rows)
