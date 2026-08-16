"""Analysis orchestration: queue, SSE, degrade on one adapter, persist, diff."""

from __future__ import annotations

import os

from fastapi.testclient import TestClient

from deal_engine.analysis.store import reset_analyses
from deal_engine.api.app import app
from deal_engine.api.store import reset_store


def setup_function() -> None:
    reset_store()
    reset_analyses()
    os.environ["DEAL_ENGINE_FAKE_ANALYSIS"] = "1"


def teardown_function() -> None:
    os.environ.pop("DEAL_ENGINE_FAKE_ANALYSIS", None)
    reset_analyses()


def test_post_queues_and_completes_with_named_blocked_adapter() -> None:
    with TestClient(app) as client:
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
        body = created.json()
        assert body["status"] in {"QUEUED", "RUNNING", "COMPLETE"}
        analysis_id = body["analysis_id"]
        got = client.get(f"/v1/analyses/{analysis_id}").json()
        assert got["status"] == "COMPLETE"
        assert got["result"]["verdict"]["mode"] == "INDICATIVE_ONLY"
        assert "current_egi" in got["result"]["verdict"]["blocking_unverified"]
        section9 = got["result"]["readout"]["sections"]["9"]
        assert "bea_regional" in section9
        memo = got["result"]["memo"]
        assert memo["decision"] in {"WATCH", "PASS"}
        assert memo["decision"] != "BUY"
        assert "current_egi" in memo["cannot_buy"]
        assert memo["snapshot"]
        assert "1mi" in memo["snapshot"][0]["cells"]
        listed = client.get("/v1/analyses").json()["analyses"]
        assert listed[0]["analysis_id"] == analysis_id


def test_sse_emits_stages_then_complete() -> None:
    with TestClient(app) as client:
        analysis_id = client.post(
            "/v1/analyses",
            json={"address": "2877 S Beglis Pkwy, Sulphur, LA 70665"},
        ).json()["analysis_id"]
        with client.stream("GET", f"/v1/analyses/{analysis_id}/events") as stream:
            text = "".join(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk for chunk in stream.iter_bytes())
    assert "RESOLVE" in text
    assert "DERIVE" in text
    assert "SNAPSHOT" in text
    assert "UNDERWRITE" in text
    assert "READOUT" in text
    assert "COMPLETE" in text
    assert text.index("RESOLVE") < text.index("DERIVE") < text.index("COMPLETE")


def test_diff_two_runs_of_same_address() -> None:
    with TestClient(app) as client:
        a = client.post("/v1/analyses", json={"address": "2877 S Beglis Pkwy, Sulphur, LA 70665"}).json()["analysis_id"]
        b = client.post("/v1/analyses", json={"address": "2877 S Beglis Pkwy, Sulphur, LA 70665"}).json()["analysis_id"]
        assert a != b
        diff = client.get(f"/v1/analyses/{a}/diff/{b}").json()
        assert "readout_changed" in diff
