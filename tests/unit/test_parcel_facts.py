"""Manual parcel facts and comps require five-field provenance. Ask is never VERIFIED."""

from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from deal_engine.analysis.store import reset_analyses
from deal_engine.api.app import app
from deal_engine.api.store import reset_store
from deal_engine.readout.features import FeatureBag
from deal_engine.readout.rules import fire_rules
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.provenance import InputStatus

PROVENANCE = {
    "source_url": "https://example.test/assessor/parcel-1",
    "source_name": "Calcasieu Parish Assessor",
    "retrieved_date": "2026-08-15",
    "entered_by": "analyst",
}


def setup_function() -> None:
    reset_store()
    reset_analyses()


def teardown_function() -> None:
    import os

    os.environ.pop("DEAL_ENGINE_FAKE_ANALYSIS", None)
    reset_analyses()


def _client() -> TestClient:
    return TestClient(app)


def _create_analysis(client: TestClient) -> str:
    import os

    os.environ["DEAL_ENGINE_FAKE_ANALYSIS"] = "1"
    created = client.post(
        "/v1/analyses",
        json={
            "address": "2877 S Beglis Pkwy, Sulphur, LA 70665",
            "units": 120,
            "year_built": 2006,
            "asking_price": "5000000",
        },
    )
    assert created.status_code == 200
    return created.json()["analysis_id"]


def test_cannot_save_parcel_fact_without_all_five_fields() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    response = client.put(
        f"/v1/analyses/{analysis_id}/parcel-facts",
        json={"facts": [{"field_code": "assessed_value_total", "value": "3200000"}]},
    )
    assert response.status_code == 422


def test_cannot_save_comp_without_provenance() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    response = client.post(
        f"/v1/analyses/{analysis_id}/comps",
        json={"address": "100 Main St", "sale_price": "4000000", "units": 80},
    )
    assert response.status_code == 422


def test_ask_cannot_be_verified() -> None:
    deal = peppermill_deal()
    assert deal.purchase_price.status is InputStatus.ASSUMED
    client = _client()
    analysis_id = _create_analysis(client)
    body = client.get(f"/v1/analyses/{analysis_id}").json()
    status = body["result"]["underwrite"]["inputs"]["purchase_price"]["status"]
    assert status == "ASSUMED"
    pep = client.get("/v1/deals/peppermill").json()
    assert pep["inputs"]["purchase_price"]["status"] == "ASSUMED"


def test_lura_true_is_critical_on_verdict() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    response = client.put(
        f"/v1/analyses/{analysis_id}/parcel-facts",
        json={
            "facts": [
                {
                    "field_code": "lura_recorded",
                    "value": "true",
                    "source_url": "https://example.test/clerk/lura",
                    "source_name": "Calcasieu Clerk of Court",
                    "retrieved_date": "2026-08-15",
                    "entered_by": "analyst",
                }
            ]
        },
    )
    assert response.status_code == 200
    memo = response.json()["memo"]
    codes = {row["rule_code"] for row in memo["findings"]}
    assert "lura_recorded" in codes
    assert memo["findings"][0]["severity"] == "CRITICAL"


def test_price_to_assessed_ratio_high_when_ask_exceeds_140pct() -> None:
    bag = FeatureBag(
        [
            {
                "metric_code": "assessed_value_total",
                "geo_type": "parcel",
                "geo_code": "subject",
                "value": "3000000",
                "moe": None,
                "vintage": "assessor",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": PROVENANCE["source_url"],
                "source_code": "parcel_manual",
                "subject_address": "2877 S Beglis Pkwy, Sulphur, LA 70665",
            }
        ],
        subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        tract="22019003300",
        county="22019",
    )
    fired = fire_rules(bag, deal_units=120, year_built=2006, asking_price=Decimal("5000000"))
    codes = {item.rule_code for item in fired}
    assert "price_to_assessed_ratio" in codes
    item = next(row for row in fired if row.rule_code == "price_to_assessed_ratio")
    assert item.severity == "HIGH"


def test_complete_parcel_fact_rebuilds_memo_with_ratio() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    response = client.put(
        f"/v1/analyses/{analysis_id}/parcel-facts",
        json={
            "facts": [
                {
                    "field_code": "assessed_value_total",
                    "value": "3000000",
                    **PROVENANCE,
                }
            ]
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert PROVENANCE["source_url"] in body["facts"][0]["source_url"]
    checking = " ".join(row["sentence"] for row in body["memo"]["worth_checking"])
    findings = " ".join(row["sentence"] for row in body["memo"]["findings"])
    assert "assessed" in (checking + findings).lower()


def test_cannot_save_comp_survey_without_provenance() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    response = client.post(
        f"/v1/analyses/{analysis_id}/comp-surveys",
        json={"name": "Oaks", "address": "1 Oak St", "rent_2br": "950", "survey_date": "2026-08-16"},
    )
    assert response.status_code == 422


def test_comp_survey_occupancy_gap_high_and_skips_rent_without_subject() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    response = client.post(
        f"/v1/analyses/{analysis_id}/comp-surveys",
        json={
            "name": "Oaks at Beglis",
            "address": "100 Nearby Rd, Sulphur, LA 70665",
            "rent_2br": "1100",
            "occupancy": "0.90",
            "survey_date": "2026-08-16",
            **PROVENANCE,
        },
    )
    assert response.status_code == 200
    body = response.json()
    obs = body["result"]["observations"]
    codes = {row["metric_code"] for row in obs}
    assert "comp_occupancy_median" in codes
    assert "subject_rent_vs_comp_median" not in codes
    fired = {row["rule_code"] for row in body["memo"]["findings"]} | {
        row["rule_code"] for row in body["memo"]["worth_checking"]
    }
    assert "comp_occupancy_gap" in fired


def test_subject_rent_vs_comp_median_only_when_both_exist() -> None:
    client = _client()
    analysis_id = _create_analysis(client)
    patched = client.patch(f"/v1/analyses/{analysis_id}", json={"in_place_rent_2br": "900"})
    assert patched.status_code == 200
    response = client.post(
        f"/v1/analyses/{analysis_id}/comp-surveys",
        json={
            "name": "Oaks",
            "address": "100 Nearby Rd",
            "rent_2br": "1100",
            "occupancy": "0.80",
            "survey_date": "2026-08-16",
            **PROVENANCE,
        },
    )
    assert response.status_code == 200
    codes = {row["metric_code"]: row for row in response.json()["result"]["observations"]}
    assert "subject_rent_vs_comp_median" in codes
    assert Decimal(codes["subject_rent_vs_comp_median"]["value"]) == Decimal("-200")
