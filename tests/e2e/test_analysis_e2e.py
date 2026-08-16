"""Full analysis from an empty database; one failed adapter does not kill the run."""

from __future__ import annotations

import os

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.analysis.runner import run_analysis
from deal_engine.analysis.store import create_analysis, reset_analyses
from deal_engine.analysis.types import AnalysisStatus


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_analysis_from_empty_db_degrades_named_adapter(
    db_engine: AsyncEngine, ingest_http_mock: object
) -> None:
    _ = ingest_http_mock
    os.environ.pop("DEAL_ENGINE_FAKE_ANALYSIS", None)
    reset_analyses()
    rec = create_analysis(
        address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        units=120,
        year_built=2006,
        asking_price="5000000",
    )
    async with httpx.AsyncClient() as client:
        finished = await run_analysis(rec.analysis_id, engine=db_engine, client=client)
    assert finished.status is AnalysisStatus.COMPLETE
    assert finished.result is not None
    section9 = finished.result["readout"]["sections"]["9"]
    runs = finished.result["adapter_runs"]
    blocked = [r for r in runs if r["status"] in {"BLOCKED_EXTERNAL", "FAILED"}]
    if blocked:
        assert any(r["adapter"] in section9 for r in blocked)
    assert finished.result["verdict"]["mode"] == "INDICATIVE_ONLY"
    assert "current_egi" in finished.result["verdict"]["blocking_unverified"]
