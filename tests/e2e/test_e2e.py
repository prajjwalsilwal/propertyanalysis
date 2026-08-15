from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlparse

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.ingest import ingest_market
from deal_engine.report import build_report


def _assert_report_contract(report: dict[object, object], market_id: str) -> None:
    assert report["market_id"] == market_id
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
    db_engine: AsyncEngine, geocoder_mock: object
) -> None:
    _ = geocoder_mock
    async with httpx.AsyncClient() as client:
        summary = await ingest_market(
            "sulphur_la",
            engine=db_engine,
            client=client,
            apply=True,
        )
    assert summary.market_id == "sulphur_la"
    assert summary.geo["county"] == "22019"
    report = await build_report("sulphur_la", engine=db_engine)
    payload = json.dumps(report)
    json.loads(payload)
    _assert_report_contract(report, "sulphur_la")
