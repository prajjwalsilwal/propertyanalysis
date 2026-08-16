from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlparse

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.completeness import live_gate_failures
from deal_engine.ingest import ingest_market
from deal_engine.report import build_report


def _assert_report_contract(report: dict[object, object], market_id: str) -> None:
    assert report["market_id"] == market_id
    assert report.get("subject_address")
    assert report["run_status"] in {"SUCCESS", "DEGRADED", "FAILED"}
    assert "missing_credentials" in report
    assert "completeness" in report
    completeness = report["completeness"]
    assert isinstance(completeness, dict)
    assert "overall_fraction" in completeness
    assert "layers" in completeness
    fraction = completeness["overall_fraction"]
    assert isinstance(fraction, float)
    assert 0.0 <= fraction <= 1.0
    declared = completeness["declared_metrics"]
    populated = completeness["populated_metrics"]
    assert isinstance(declared, int)
    assert isinstance(populated, int)
    if declared:
        assert fraction == pytest.approx(populated / declared)
    observations = report["observations"]
    assert isinstance(observations, list)
    for obs in observations:
        assert isinstance(obs, dict)
        assert obs["retrieval_url"]
        parsed = urlparse(str(obs["retrieval_url"]))
        assert parsed.scheme in {"http", "https"}
        assert parsed.hostname
        assert obs["retrieved_at"]
        datetime.fromisoformat(str(obs["retrieved_at"]))
        if obs["value"] is not None:
            float(str(obs["value"]))


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_e2e_sulphur_ingest_and_report(
    db_engine: AsyncEngine, ingest_http_mock: object
) -> None:
    _ = ingest_http_mock
    async with httpx.AsyncClient() as client:
        summary = await ingest_market(
            "sulphur_la",
            engine=db_engine,
            client=client,
            apply=True,
        )
    assert summary.market_id == "sulphur_la"
    assert summary.geo["county"] == "22019"
    assert summary.geo["address"] == "2877 S Beglis Pkwy, Sulphur, LA 70665"
    report = await build_report("sulphur_la", engine=db_engine)
    payload = json.dumps(report)
    json.loads(payload)
    _assert_report_contract(report, "sulphur_la")
    assert report["subject_address"] == "2877 S Beglis Pkwy, Sulphur, LA 70665"
    assert report["observation_count"] > 0
    assert "run_status" in report
    from deal_engine.settings import missing_production_credentials

    if missing_production_credentials():
        assert report["run_status"] == "DEGRADED"
        assert report["missing_credentials"]
    failures = live_gate_failures(
        report["completeness"],
        [
            {"adapter": run.adapter, "status": run.status, "rows_written": run.rows_written}
            for run in summary.runs
        ],
        observations=report["observations"],
        subject_address=str(report.get("subject_address") or ""),
    )
    assert failures == [], failures
    ring_derived = {
        obs["geo_code"]
        for obs in report["observations"]
        if obs["metric_code"] == "affordable_rent_30pct_renter_median" and obs["geo_type"] == "ring"
    }
    assert {"1mi", "3mi", "5mi"} <= ring_derived
    from deal_engine.report import render_report_text

    text = render_report_text(report, discrepancies="(none)")
    assert text.index("RING TABLES") < text.index("COUNTY CONTEXT")
    assert "ring:1mi" in text
