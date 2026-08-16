"""IC memo: snapshot never substitutes geos; PASS only on flood_in_sfha; never BUY when P1 blocked."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.readout.features import FeatureBag
from deal_engine.readout.memo import build_memo
from deal_engine.readout.rules import fire_rules


def _bag(**metrics: object) -> FeatureBag:
    rows = []
    for key, value in metrics.items():
        metric, geo_type, geo_code = key.split("|")
        moe = None
        vintage = "acs5_2023"
        if isinstance(value, tuple):
            amount = value[0]
            if len(value) > 1:
                moe = value[1]
            if len(value) > 2:
                vintage = str(value[2])
        else:
            amount = value
        rows.append(
            {
                "metric_code": metric,
                "geo_type": geo_type,
                "geo_code": geo_code,
                "value": str(amount) if amount is not None else None,
                "moe": None if moe is None else str(moe),
                "vintage": vintage,
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/x",
                "source_code": "census_acs",
                "subject_address": "2877 S Beglis Pkwy, Sulphur, LA 70665",
            }
        )
    return FeatureBag(
        rows,
        subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        tract="22019003300",
        county="22019",
        ring="1mi",
    )


def _memo(bag: FeatureBag, **kwargs: object) -> object:
    fired = fire_rules(
        bag,
        deal_units=kwargs.get("deal_units", 120),  # type: ignore[arg-type]
        year_built=kwargs.get("year_built", 2006),  # type: ignore[arg-type]
        asking_price=kwargs.get("asking_price", Decimal("5000000")),  # type: ignore[arg-type]
    )
    return build_memo(
        bag=bag,
        fired=fired,
        asking_price=kwargs.get("asking_price", Decimal("5000000")),  # type: ignore[arg-type]
        blocking_unverified=list(kwargs.get("blocking", ["current_egi", "current_occupancy", "opex_line_items"])),  # type: ignore[arg-type]
        adapter_runs=list(kwargs.get("adapter_runs", [])),  # type: ignore[arg-type]
        gaps=list(kwargs.get("gaps", [])),  # type: ignore[arg-type]
        mode=str(kwargs.get("mode", "INDICATIVE_ONLY")),
    )


def test_snapshot_does_not_fill_missing_1mi_from_tract_or_county() -> None:
    bag = _bag(**{"acs_median_hh_income_renter|tract|22019003300": "35000"})
    memo = _memo(bag)
    row = next(r for r in memo.snapshot if r["metric"] == "acs_median_hh_income_renter")
    assert row["cells"]["1mi"]["value"] is None
    assert row["cells"]["3mi"]["value"] is None
    assert row["cells"]["5mi"]["value"] is None
    assert row["cells"]["county"]["value"] is None
    assert row["cells"]["tract"]["value"] == "35000"
    assert "census_acs" in (row["cells"]["tract"]["title"] or "")


def test_pass_only_when_flood_in_sfha_fired() -> None:
    dry = _memo(_bag(**{"flood_sfha|block|x": "F"}))
    wet = _memo(_bag(**{"flood_sfha|block|x": "T"}))
    empty = _memo(_bag())
    assert dry.decision == "WATCH"
    assert wet.decision == "PASS"
    assert empty.decision == "WATCH"
    assert dry.decision != "BUY"
    assert wet.decision != "BUY"


def test_never_buy_when_p1_blockers_present() -> None:
    memo = _memo(_bag(), blocking=["current_egi", "current_occupancy", "opex_line_items"])
    assert memo.decision != "BUY"
    assert "BUY" not in memo.decision
    assert memo.cannot_buy == ["current_egi", "current_occupancy", "opex_line_items"]
    assert memo.ask == "5000000"


def test_blockers_lead_with_books_not_code_cycle() -> None:
    memo = _memo(_bag(), year_built=2006, blocking=["current_egi", "current_occupancy", "opex_line_items"])
    assert "cannot buy" in memo.headline.lower()
    why = memo.why.lower()
    assert "income" in why or "expense" in why or "books" in why
    assert "uniform construction code" not in why
    assert "la_code_cycle" not in [row["rule_code"] for row in memo.findings]
    titles = " ".join(item["title"].lower() for item in memo.checklist)
    assert "insurance" in titles
    assert "rent roll" in titles
    assert "t-12" in titles
    who = " ".join(item["ask_who"].lower() for item in memo.checklist)
    assert "seller" in who or "broker" in who
    checking = " ".join(row["sentence"] for row in memo.worth_checking).lower()
    assert "permit" in checking
    assert "not a pass/fail" in checking or "not a no" in checking


def test_posture_adverse_when_high_rule_fires() -> None:
    memo = _memo(_bag(), year_built=2006)
    assert memo.posture == "ADVERSE"
    assert any("permit" in row["sentence"].lower() for row in memo.worth_checking)
    assert all("[" not in f["sentence"] or "metric" not in f["sentence"] for f in memo.findings)


def test_posture_incomplete_when_no_rules_fire() -> None:
    fired = fire_rules(_bag(), deal_units=None, year_built=None, asking_price=None)
    memo = build_memo(
        bag=_bag(),
        fired=fired,
        asking_price=None,
        blocking_unverified=[],
        adapter_runs=[],
        gaps=[],
        insurance_absent=False,
        lura_recorded=False,
        purchase_verified=True,
    )
    assert memo.posture == "INCOMPLETE"
    assert memo.decision == "WATCH"
