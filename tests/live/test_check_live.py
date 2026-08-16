"""Live Sulphur ingest. Real HTTP. Fails on empty-store completeness."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.completeness import live_gate_failures
from deal_engine.ingest import IngestSummary

pytestmark = pytest.mark.live


@pytest.mark.asyncio
async def test_check_live_sulphur(
    live_sulphur: tuple[IngestSummary, dict[str, Any], AsyncEngine],
) -> None:
    summary, report, _engine = live_sulphur
    assert report["observation_count"] > 0
    assert report["run_status"] in {"SUCCESS", "DEGRADED", "FAILED"}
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
