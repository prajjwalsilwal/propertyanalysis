from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from deal_engine.api.store import get_deal, list_deal_ids, patch_purchase_price
from deal_engine.db.engine import apply_schema, make_engine
from deal_engine.db.tables import property_table
from deal_engine.db.writer import persist_geo_key_set
from deal_engine.geo.resolver import resolve_address
from deal_engine.http_client import build_client
from deal_engine.ingest import ingest_market
from deal_engine.logging import configure_logging
from deal_engine.report import build_report
from deal_engine.settings import get_settings
from deal_engine.underwrite.engine import UnderwriteResult, underwrite
from deal_engine.underwrite.model import Deal
from deal_engine.underwrite.serialize import deal_html, result_view

configure_logging()
app = FastAPI(title="deal-engine", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


class AddressBody(BaseModel):
    address: str


class PropertyBody(BaseModel):
    address: str
    units: int | None = None
    year_built: int | None = None
    name: str | None = None


class IngestBody(BaseModel):
    adapters: list[str] | None = Field(default=None)


class DealPatchBody(BaseModel):
    purchase_price: Decimal


@app.post("/v1/geo/resolve")
async def geo_resolve(body: AddressBody) -> dict[str, Any]:
    client = build_client()
    try:
        geo = await resolve_address(client, body.address)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await client.aclose()
    return geo.model_dump()


@app.post("/v1/markets/{market_id}/ingest")
async def market_ingest(market_id: str, body: IngestBody | None = None) -> dict[str, Any]:
    codes = body.adapters if body else None
    summary = await ingest_market(market_id, adapter_codes=codes)
    return summary.as_dict()


@app.get("/v1/markets/{market_id}/profile")
async def market_profile(market_id: str) -> dict[str, Any]:
    return await build_report(market_id)


@app.get("/v1/markets/{market_id}/series")
async def market_series(market_id: str, metric: str, geo_type: str) -> dict[str, Any]:
    report = await build_report(market_id)
    rows = [
        obs
        for obs in report["observations"]
        if obs["metric_code"] == metric and obs["geo_type"] == geo_type
    ]
    return {"market_id": market_id, "metric": metric, "geo_type": geo_type, "series": rows}


@app.get("/v1/markets/{market_id}/completeness")
async def market_completeness(market_id: str) -> dict[str, Any]:
    report = await build_report(market_id)
    completeness: dict[str, Any] = report["completeness"]
    return completeness


@app.post("/v1/properties")
async def create_property(body: PropertyBody) -> dict[str, Any]:
    settings = get_settings()
    engine = make_engine(settings=settings)
    client = build_client()
    try:
        await apply_schema(engine)
        geo = await resolve_address(client, body.address)
        async with engine.begin() as conn:
            await persist_geo_key_set(conn, geo)
            stmt = (
                property_table.insert()
                .values(
                    name=body.name,
                    address=body.address,
                    lat=geo.lat,
                    lon=geo.lon,
                    geo_key_set=geo.model_dump(mode="json"),
                    units=body.units,
                    year_built=body.year_built,
                )
                .returning(property_table.c.property_id)
            )
            result = await conn.execute(stmt)
            property_id = int(result.scalar_one())
        return {"property_id": property_id, "geo": geo.model_dump()}
    finally:
        await client.aclose()
        await engine.dispose()


@app.get("/v1/properties/{property_id}/context")
async def property_context(property_id: int) -> dict[str, Any]:
    settings = get_settings()
    engine = make_engine(settings=settings)
    try:
        async with engine.connect() as conn:
            stmt = select(property_table).where(property_table.c.property_id == property_id)
            result = await conn.execute(stmt)
            row = result.mappings().first()
            if row is None:
                raise HTTPException(status_code=404, detail="property not found")
            return {
                "property_id": property_id,
                "address": row["address"],
                "lat": row["lat"],
                "lon": row["lon"],
                "geo_key_set": row["geo_key_set"],
                "units": row["units"],
                "year_built": row["year_built"],
            }
    finally:
        await engine.dispose()


def _underwrite_or_404(deal_id: str) -> tuple[Deal, UnderwriteResult]:
    deal = get_deal(deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="deal not found")
    return deal, underwrite(deal)


@app.get("/v1/deals")
def deals_list() -> dict[str, Any]:
    deals: list[dict[str, Any]] = []
    for deal_id, deal in list_deal_ids():
        result = underwrite(deal)
        view = result_view(deal, result)
        deals.append(
            {
                "id": deal_id,
                "name": view["name"],
                "address": view["address"],
                "units": view["units"],
                "ask": view["purchase_price"],
                "price_per_unit": view["price_per_unit"],
                "max_supportable_price": view["max_supportable_price"],
                "mode": view["mode"],
                "recommendation": view["recommendation"],
                "verified_count": view["verified_count"],
                "verified_denominator": view["verified_denominator"],
                "confidence_weight": view["confidence_weight"],
                "delta_to_ask": None if result.delta_to_ask is None else str(result.delta_to_ask),
            }
        )
    return {"deals": deals}


@app.get("/v1/deals/{deal_id}")
def deal_get(deal_id: str) -> dict[str, Any]:
    deal, result = _underwrite_or_404(deal_id)
    return result_view(deal, result)


@app.patch("/v1/deals/{deal_id}")
def deal_patch(deal_id: str, body: DealPatchBody) -> dict[str, Any]:
    deal = patch_purchase_price(deal_id, body.purchase_price)
    if deal is None:
        raise HTTPException(status_code=404, detail="deal not found")
    return result_view(deal, underwrite(deal))


@app.get("/deals/{deal_id}")
def deal_page(deal_id: str) -> HTMLResponse:
    deal, result = _underwrite_or_404(deal_id)
    return HTMLResponse(deal_html(deal, result, deal_id=deal_id))


@app.get("/v1/deals/{deal_id}/simulation")
def deal_simulation(deal_id: str) -> dict[str, Any]:
    from deal_engine.underwrite.monte_carlo import monte_carlo

    deal = get_deal(deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="deal not found")
    out = monte_carlo(deal, runs=256, seed=7)
    return {
        "runs": out["runs"],
        "probability_of_clearing_hurdle": out["probability_of_clearing_hurdle"],
        "irr": {k: str(v) for k, v in out["irr"].items()},
        "em": {k: str(v) for k, v in out["em"].items()},
        "dscr_min": {k: str(v) for k, v in out["dscr_min"].items()},
        "tornado": [
            {
                **row,
                "swing": str(row["swing"]),
                "low_irr": str(row["low_irr"]),
                "high_irr": str(row["high_irr"]),
                "base_irr": str(row["base_irr"]),
            }
            for row in out["tornado"]
        ],
    }


if WEB_DIST.is_dir():
    app.mount("/ui", StaticFiles(directory=WEB_DIST, html=True), name="ui")
