from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import respx
from sqlalchemy.ext.asyncio import AsyncEngine

from deal_engine.db.engine import apply_schema, make_engine, reset_analytics_store
from deal_engine.types import GeoKeySet

# psycopg async cannot use Windows ProactorEventLoop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "http"


def load_fixture(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def sulphur_geo() -> GeoKeySet:
    return GeoKeySet(
        address="500 N Huntington Ave, Sulphur, LA 70663",
        matched_address="500 N HUNTINGTON ST, SULPHUR, LA, 70663",
        lat=30.24202268776,
        lon=-93.377406389076,
        state="22",
        county="22019",
        place="2273640",
        tract="22019002800",
        block="220190028001011",
        cbsa="29340",
        zcta="70663",
        school_district="2200330",
        names={"county": "Calcasieu Parish", "place": "Sulphur city"},
        retrieval_url="https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress",
        retrieved_at_iso="2026-08-15T00:00:00+00:00",
    )


@pytest.fixture
def geocoder_mock() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        router.get("https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress").mock(
            side_effect=_geocoder_side_effect
        )
        router.route().mock(return_value=httpx.Response(404, text="unmocked in test"))
        yield router


def _geocoder_side_effect(request: httpx.Request) -> httpx.Response:
    params = dict(request.url.params)
    address = params.get("address", "")
    extra = "layers" in params
    if "Monroe" in address:
        name = "census_geocoder_monroe_extra.json" if extra else "census_geocoder_monroe_default.json"
    else:
        name = "census_geocoder_extra.json" if extra else "census_geocoder_default.json"
    return httpx.Response(200, json=load_fixture(name))


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    env_url = os.environ.get("TEST_DATABASE_URL")
    if env_url:
        yield env_url
        return
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgis/postgis:16-3.4") as container:
        url = container.get_connection_url()
        if url.startswith("postgresql+psycopg2://"):
            url = url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        yield url


@pytest_asyncio.fixture
async def db_engine(postgres_url: str) -> AsyncIterator[AsyncEngine]:
    engine = make_engine(postgres_url)
    await apply_schema(engine)
    async with engine.begin() as conn:
        await reset_analytics_store(conn)
    yield engine
    await engine.dispose()
