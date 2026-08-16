"""Deal HTTP contract: Peppermill is INDICATIVE_ONLY; HTML stamps confidence (P4)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from deal_engine.api.app import app
from deal_engine.api.store import reset_store


def setup_function() -> None:
    reset_store()


def test_list_deals_includes_peppermill() -> None:
    client = TestClient(app)
    response = client.get("/v1/deals")
    assert response.status_code == 200
    names = [row["name"] for row in response.json()["deals"]]
    assert "Peppermill" in names
    pep = next(row for row in response.json()["deals"] if row["name"] == "Peppermill")
    assert pep["mode"] == "INDICATIVE_ONLY"
    assert pep["max_supportable_price"] is not None
    assert "WATCH" in pep["recommendation"]
    assert "2877 S Beglis Pkwy" in pep["address"]


def test_peppermill_json_names_blocking_inputs() -> None:
    client = TestClient(app)
    body = client.get("/v1/deals/peppermill").json()
    assert body["mode"] == "INDICATIVE_ONLY"
    assert body["max_supportable_price"] is not None
    assert body["conditional_on"] == ["current_egi", "opex_line_items", "current_occupancy"]
    assert "current_egi" in body["blocking_unverified"]
    assert "opex_line_items" in body["blocking_unverified"]
    assert body["inputs"]["purchase_price"]["status"] == "ASSUMED"
    assert body["inputs"]["current_egi"]["status"] == "ASSUMED"


def test_p4_html_print_stylesheet_stamps_confidence() -> None:
    client = TestClient(app)
    response = client.get("/deals/peppermill")
    assert response.status_code == 200
    html = response.text
    assert "2877 S Beglis Pkwy" in html
    assert 'data-testid="confidence"' in html
    assert "verified" in html.lower()
    assert "@media print" in html
    assert "INDICATIVE_ONLY" in html
    assert 'data-testid="purchase-price"' in html


def test_patch_purchase_price_updates_price_per_unit_and_stays_indicative() -> None:
    client = TestClient(app)
    response = client.patch("/v1/deals/peppermill", json={"purchase_price": "4500000"})
    assert response.status_code == 200
    body = response.json()
    assert body["purchase_price"] == "4500000"
    assert body["mode"] == "INDICATIVE_ONLY"
    assert body["max_supportable_price"] is not None
    assert body["price_per_unit"].startswith("37500")
    html = client.get("/deals/peppermill").text
    assert "37500" in html.replace(",", "")
