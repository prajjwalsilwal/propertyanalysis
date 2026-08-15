"""Session-scoped live Sulphur ingest shared by check-live and golden-value tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.db.engine import apply_schema, make_engine, reset_analytics_store
from deal_engine.http_client import build_client
from deal_engine.ingest import IngestSummary, ingest_market
from deal_engine.report import build_report


@pytest_asyncio.fixture(scope="session")
async def live_sulphur(postgres_url: str) -> AsyncIterator[tuple[IngestSummary, dict[str, object], AsyncEngine]]:
    engine = make_engine(postgres_url)
    await apply_schema(engine)
    async with engine.begin() as conn:
        await reset_analytics_store(conn)
    client = build_client()
    try:
        summary = await ingest_market("sulphur_la", engine=engine, client=client, apply=True)
        report = await build_report("sulphur_la", engine=engine)
    finally:
        await client.aclose()
    yield summary, report, engine
    await engine.dispose()
