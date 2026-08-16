"""Severity ranks: CRITICAL first; flood is CRITICAL; facts are INFO; verdict holds at most three."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.readout.features import FeatureBag
from deal_engine.readout.memo import SEVERITY_RANK, build_memo
from deal_engine.readout.rules import RULES, fire_rules


def _bag(**metrics: object) -> FeatureBag:
    rows = []
    for key, value in metrics.items():
        metric, geo_type, geo_code = key.split("|")
        rows.append(
            {
                "metric_code": metric,
                "geo_type": geo_type,
                "geo_code": geo_code,
                "value": str(value) if value is not None else None,
                "moe": None,
                "vintage": "acs5_2023",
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


def test_severity_rank_order() -> None:
    assert SEVERITY_RANK["CRITICAL"] < SEVERITY_RANK["HIGH"] < SEVERITY_RANK["MEDIUM"] < SEVERITY_RANK["INFO"]


def test_flood_in_sfha_is_critical() -> None:
    rule = next(r for r in RULES if r.code == "flood_in_sfha")
    assert rule.severity == "CRITICAL"


def test_fact_rules_are_info() -> None:
    facts = [r for r in RULES if r.code.startswith("fact_")]
    assert facts
    assert all(r.severity == "INFO" for r in facts)


def test_verdict_findings_are_critical_first_and_at_most_three() -> None:
    bag = _bag(**{"flood_sfha|block|x": "T"})
    fired = fire_rules(bag, deal_units=120, year_built=2006, asking_price=Decimal("5000000"))
    memo = build_memo(
        bag=bag,
        fired=fired,
        asking_price=Decimal("5000000"),
        blocking_unverified=["current_egi"],
        adapter_runs=[],
        gaps=[],
        insurance_absent=True,
        lura_recorded=None,
        purchase_verified=False,
    )
    assert len(memo.findings) <= 3
    ranks = [SEVERITY_RANK[f["severity"]] for f in memo.findings]
    assert ranks == sorted(ranks)
    assert memo.findings[0]["severity"] == "CRITICAL"
    codes = {f["rule_code"] for f in memo.findings}
    assert "missing_insurance_quote" in codes or "lura_unknown" in codes or "unverified_purchase_price" in codes or "flood_in_sfha" in codes
