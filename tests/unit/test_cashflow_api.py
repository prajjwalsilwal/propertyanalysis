"""Cash-flow rows and returns fields must appear in result_view for charts."""

from __future__ import annotations

from fastapi.testclient import TestClient

from deal_engine.api.app import app
from deal_engine.api.store import reset_store
from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.serialize import result_view


def setup_function() -> None:
    reset_store()


def test_result_view_exposes_monthly_annual_and_returns() -> None:
    deal = peppermill_deal(justified_opex=True, loan_type="BANK")
    result = underwrite(deal)
    view = result_view(deal, result)
    assert len(view["monthly"]) == len(result.monthly)
    assert set(view["monthly"][0]) == {
        "month",
        "occupancy",
        "egi",
        "opex",
        "noi",
        "debt_service",
        "cash_flow",
    }
    assert all(isinstance(v, str) for v in view["monthly"][0].values())
    assert len(view["annual"]) == len(result.annual)
    assert set(view["annual"][0]) == {"year", "noi", "debt_service", "cash_flow"}
    assert len(view["coc"]) == len(result.coc)
    assert view["noi_current"] == str(result.noi_current)
    assert view["exit_cap"] == str(result.exit_cap)
    assert view["annual_debt_service"] == str(result.annual_debt_service)
    assert view["equity_required"] == str(result.equity_required)
    assert view["debt_yield_current"] == str(result.debt_yield_current)
    assert view["debt_yield_stabilized"] == str(result.debt_yield_stabilized)
    assert view["unlevered_irr"] == str(result.unlevered_irr)
    assert view["peak_equity"] == str(result.peak_equity)


def test_analysis_simulation_endpoint_returns_percentiles() -> None:
    from deal_engine.analysis.store import create_analysis, put_analysis
    from deal_engine.analysis.types import AnalysisStatus

    rec = create_analysis(
        address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        units=120,
        year_built=2006,
        asking_price="5000000",
        current_occupancy="0.78",
    )
    rec.status = AnalysisStatus.COMPLETE
    put_analysis(rec)
    client = TestClient(app)
    response = client.get(f"/v1/analyses/{rec.analysis_id}/simulation")
    assert response.status_code == 200
    body = response.json()
    assert body["runs"] == 256
    assert "p10" in body["irr"] and "p50" in body["irr"] and "p90" in body["irr"]
    assert "p10" in body["em"]
    assert "p10" in body["dscr_min"]
    assert isinstance(body["tornado"], list)
    assert body["tornado"]
    assert "swing" in body["tornado"][0]


def test_analysis_simulation_requires_deal_inputs() -> None:
    from deal_engine.analysis.store import create_analysis, put_analysis
    from deal_engine.analysis.types import AnalysisStatus

    rec = create_analysis(address="2877 S Beglis Pkwy, Sulphur, LA 70665")
    rec.status = AnalysisStatus.COMPLETE
    put_analysis(rec)
    client = TestClient(app)
    response = client.get(f"/v1/analyses/{rec.analysis_id}/simulation")
    assert response.status_code == 400
