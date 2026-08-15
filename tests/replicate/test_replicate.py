from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlparse

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.ingest import ingest_market
from deal_engine.report import build_report


@pytest.mark.replicate
@pytest.mark.asyncio
async def test_replicate_monroe_zero_code_changes(
    db_engine: AsyncEngine, ingest_http_mock: object
) -> None:
    """Monroe is config-only. If this needs Python edits, the abstraction failed."""
    _ = ingest_http_mock
    async with httpx.AsyncClient() as client:
        summary = await ingest_market(
            "monroe_la",
            engine=db_engine,
            client=client,
            apply=True,
        )
    assert summary.market_id == "monroe_la"
    assert summary.geo["county"] == "22073"
    report = await build_report("monroe_la", engine=db_engine)
    json.loads(json.dumps(report))
    completeness = report["completeness"]
    assert completeness["overall_fraction"] >= 0.0
    for obs in report["observations"]:
        parsed = urlparse(str(obs["retrieval_url"]))
        assert parsed.scheme in {"http", "https"}
        datetime.fromisoformat(str(obs["retrieved_at"]))
