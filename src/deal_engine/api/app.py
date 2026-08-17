from __future__ import annotations

import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from deal_engine.analysis.parcel import (
    CompSaleIn,
    CompSurveyIn,
    ParcelFactsBody,
    comp_as_dict,
    fact_as_dict,
    survey_as_dict,
)
from deal_engine.analysis.store import create_analysis, get_analysis, list_analyses, put_analysis
from deal_engine.analysis.types import AnalysisStatus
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


class AnalysisBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str
    units: int | None = None
    year_built: int | None = None
    asking_price: Decimal | None = None
    in_place_rent_2br: Decimal | None = None
    current_occupancy: Decimal | None = None
    hold_years: int | None = None


class AnalysisPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    in_place_rent_2br: Decimal | None = None
    current_occupancy: Decimal | None = None
    hold_years: int | None = None


def _analysis_summary(rec: Any) -> dict[str, Any]:
    return {
        "analysis_id": rec.analysis_id,
        "status": rec.status.value,
        "address": rec.address,
        "units": rec.units,
        "year_built": rec.year_built,
        "asking_price": rec.asking_price,
        "created_at": rec.created_at,
        "error": rec.error,
        "result": rec.result,
        "events": rec.events,
        "parcel_facts": rec.parcel_facts,
        "comps": rec.comps,
        "comp_surveys": rec.comp_surveys,
        "in_place_rent_2br": rec.in_place_rent_2br,
        "current_occupancy": rec.current_occupancy,
        "hold_years": rec.hold_years,
    }


def _run_analysis_job(analysis_id: str) -> None:
    """Run ingest on a Selector loop. Uvicorn's Windows Proactor loop cannot use psycopg."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(_run_analysis_async(analysis_id))


async def _run_analysis_async(analysis_id: str) -> None:
    from deal_engine.analysis.runner import run_analysis

    await run_analysis(analysis_id)


@app.post("/v1/analyses")
async def analysis_create(body: AnalysisBody, background_tasks: BackgroundTasks) -> dict[str, Any]:
    rec = create_analysis(
        address=body.address,
        units=body.units,
        year_built=body.year_built,
        asking_price=None if body.asking_price is None else str(body.asking_price),
        in_place_rent_2br=None if body.in_place_rent_2br is None else str(body.in_place_rent_2br),
        current_occupancy=None if body.current_occupancy is None else str(body.current_occupancy),
        hold_years=body.hold_years,
    )
    background_tasks.add_task(_run_analysis_job, rec.analysis_id)
    return {"analysis_id": rec.analysis_id, "status": rec.status.value}


@app.get("/v1/analyses")
def analysis_list() -> dict[str, Any]:
    return {"analyses": [_analysis_summary(rec) for rec in list_analyses()]}


@app.get("/v1/analyses/{analysis_id}")
def analysis_get(analysis_id: str) -> dict[str, Any]:
    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    return _analysis_summary(rec)


@app.put("/v1/analyses/{analysis_id}/parcel-facts")
def analysis_put_parcel_facts(analysis_id: str, body: ParcelFactsBody) -> dict[str, Any]:
    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    rec.parcel_facts = [fact_as_dict(item) for item in body.facts]
    from deal_engine.analysis.runner import refresh_readout

    rec = refresh_readout(put_analysis(rec))
    return {
        "analysis_id": rec.analysis_id,
        "facts": rec.parcel_facts,
        "memo": None if rec.result is None else rec.result.get("memo"),
        "result": rec.result,
    }


@app.post("/v1/analyses/{analysis_id}/comps")
def analysis_post_comp(analysis_id: str, body: CompSaleIn) -> dict[str, Any]:
    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    rec.comps = [*rec.comps, comp_as_dict(body)]
    from deal_engine.analysis.runner import refresh_readout

    rec = refresh_readout(put_analysis(rec))
    return {
        "analysis_id": rec.analysis_id,
        "comps": rec.comps,
        "memo": None if rec.result is None else rec.result.get("memo"),
        "result": rec.result,
    }


@app.post("/v1/analyses/{analysis_id}/comp-surveys")
def analysis_post_comp_survey(analysis_id: str, body: CompSurveyIn) -> dict[str, Any]:
    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    rec.comp_surveys = [*rec.comp_surveys, survey_as_dict(body)]
    from deal_engine.analysis.runner import refresh_readout

    rec = refresh_readout(put_analysis(rec))
    return {
        "analysis_id": rec.analysis_id,
        "comp_surveys": rec.comp_surveys,
        "memo": None if rec.result is None else rec.result.get("memo"),
        "result": rec.result,
    }


@app.patch("/v1/analyses/{analysis_id}")
def analysis_patch(analysis_id: str, body: AnalysisPatchBody) -> dict[str, Any]:
    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    if body.in_place_rent_2br is not None:
        rec.in_place_rent_2br = str(body.in_place_rent_2br)
    if body.current_occupancy is not None:
        rec.current_occupancy = str(body.current_occupancy)
    if body.hold_years is not None:
        rec.hold_years = body.hold_years
    from deal_engine.analysis.runner import refresh_readout

    rec = refresh_readout(put_analysis(rec))
    return _analysis_summary(rec)


@app.get("/v1/analyses/{analysis_id}/events")
async def analysis_events(analysis_id: str) -> StreamingResponse:
    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")

    async def stream() -> Any:
        last = 0
        while True:
            current = get_analysis(analysis_id)
            if current is None:
                yield "event: FAILED\ndata: {\"status\":\"FAILED\"}\n\n"
                return
            for event in current.events[last:]:
                payload = json.dumps(event)
                yield f"event: {event['stage']}\ndata: {payload}\n\n"
                last += 1
            if current.status in {AnalysisStatus.COMPLETE, AnalysisStatus.FAILED}:
                yield f"event: {current.status.value}\ndata: {json.dumps({'status': current.status.value})}\n\n"
                return
            await asyncio.sleep(0.1)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/v1/analyses/{left}/diff/{right}")
def analysis_diff(left: str, right: str) -> dict[str, Any]:
    a = get_analysis(left)
    b = get_analysis(right)
    if a is None or b is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    text_a = ((a.result or {}).get("readout") or {}).get("text") or ""
    text_b = ((b.result or {}).get("readout") or {}).get("text") or ""
    return {
        "a": left,
        "b": right,
        "address_a": a.address,
        "address_b": b.address,
        "status_a": a.status.value,
        "status_b": b.status.value,
        "readout_changed": text_a != text_b,
        "text_a": text_a,
        "text_b": text_b,
    }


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
    deal = get_deal(deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="deal not found")
    return _simulation_payload(deal)


@app.get("/v1/analyses/{analysis_id}/simulation")
def analysis_simulation(analysis_id: str) -> dict[str, Any]:
    from deal_engine.analysis.runner import _deal_from_inputs

    rec = get_analysis(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    if rec.units is None or rec.year_built is None or rec.asking_price is None:
        raise HTTPException(
            status_code=400,
            detail="simulation requires units, year_built, and asking_price",
        )
    return _simulation_payload(_deal_from_inputs(rec))


def _simulation_payload(deal: Any) -> dict[str, Any]:
    from deal_engine.underwrite.monte_carlo import monte_carlo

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


ANALYSIS_SHELL = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"/><title>Deal analysis</title>
<style>
body{font-family:ui-sans-serif,system-ui;margin:1rem;font-variant-numeric:tabular-nums}
.num{text-align:right}
.print-stamp{border:2px solid #111;padding:.5rem}
@media print { nav,form,button { display:none } }
</style>
</head>
<body>
<h1>Deal analysis</h1>
<form id="f">
<label>Address <input data-testid="address" id="address" value="2877 S Beglis Pkwy, Sulphur, LA 70665"/></label>
<label>Units <input data-testid="units" id="units" value="120"/></label>
<label>Year <input data-testid="year-built" id="year" value="2006"/></label>
<label>Price <input data-testid="asking-price" id="price" value="5000000"/></label>
<p>Address alone produces the market half. Units, year built, and asking price unlock the property and financial halves.</p>
<button data-testid="run-analysis" type="submit">Run Analysis</button>
</form>
<ol data-testid="stage-list" id="stages"></ol>
<article id="out"></article>
<script>
document.getElementById('f').onsubmit = async (e) => {
  e.preventDefault();
  const body = {
    address: document.getElementById('address').value,
    units: Number(document.getElementById('units').value)||null,
    year_built: Number(document.getElementById('year').value)||null,
    asking_price: document.getElementById('price').value||null
  };
  const created = await (await fetch('/v1/analyses',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)})).json();
  const es = new EventSource('/v1/analyses/'+created.analysis_id+'/events');
  es.onmessage = (ev) => {
    const li = document.createElement('li');
    li.textContent = ev.data;
    document.getElementById('stages').appendChild(li);
  };
  const poll = async () => {
    const row = await (await fetch('/v1/analyses/'+created.analysis_id)).json();
    if (row.status !== 'COMPLETE' && row.status !== 'FAILED') { setTimeout(poll, 300); return; }
    es.close();
    const v = row.result.verdict;
    const m = row.result.memo || {};
    const geos = ['1mi','3mi','5mi','tract','county'];
    const geoLabel = { '1mi':'1 mile','3mi':'3 miles','5mi':'5 miles','tract':'this tract','county':'parish' };
    const snapRows = (m.snapshot||[]).filter(r => geos.some(g => (r.cells||{})[g] && (r.cells||{})[g].value)).map(r => {
      const cells = geos.map(g => {
        const c = (r.cells||{})[g] || {};
        if (!c.value) return '<td>—</td>';
        return '<td class="num" title="'+(c.title||'')+'">'+c.value+'</td>';
      }).join('');
      return '<tr><td>'+r.label+'</td>'+cells+'</tr>';
    }).join('');
    const checklist = (m.checklist||[]).map(item => '<li><p><b>'+item.title+'</b></p><p>'+item.ask_who+'</p><p>'+item.unlocks+'</p></li>').join('');
    const findings = (m.findings||[]).map(item =>
      '<li data-testid="finding-'+item.severity+'"><span>'+item.severity+'</span> '+item.sentence+'</li>'
    ).join('');
    const checking = (m.worth_checking||[]).map(row => {
      const sev = row.severity || 'MEDIUM';
      const sentence = row.sentence || row;
      return '<li data-testid="finding-'+sev+'">'+sentence+'</li>';
    }).join('');
    document.getElementById('out').innerHTML =
      '<section class="print-stamp" data-testid="verdict"><p data-testid="confidence">'+(m.headline||'You cannot buy this yet.')+
      '</p><p>'+(m.why||'')+'</p><ul>'+findings+'</ul><p data-testid="mode" style="position:absolute;left:-9999px">'+(v.mode==='INDICATIVE_ONLY' ? ('INDICATIVE_ONLY — verify: '+(v.blocking_unverified||[]).join(', ')) : v.mode)+
      '</p></section>'+
      '<h2>Go get these three things</h2><ol data-testid="checklist">'+checklist+'</ol>'+
      (checking ? ('<h2>Worth checking (not a no)</h2><ul>'+checking+'</ul>') : '')+
      '<details data-testid="appendix"><summary>Appendix</summary><table data-testid="snapshot"><thead><tr><th>Metric</th>'+
      geos.map(g=>'<th>'+geoLabel[g]+'</th>').join('')+'</tr></thead><tbody>'+snapRows+'</tbody></table></details>';
  };
  poll();
};
</script>
</body></html>
"""


@app.get("/", response_model=None)
def spa_root() -> Response:
    index = WEB_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return HTMLResponse(ANALYSIS_SHELL)


if WEB_DIST.is_dir():
    assets = WEB_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/ui/{path:path}")
    def spa_ui_alias(path: str) -> FileResponse:
        _ = path
        return FileResponse(WEB_DIST / "index.html")

    @app.get("/saved")
    @app.get("/analyses")
    @app.get("/analyses/{path:path}")
    def spa_pages(path: str = "") -> FileResponse:
        _ = path
        return FileResponse(WEB_DIST / "index.html")
