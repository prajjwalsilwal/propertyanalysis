"""ASSERTED_UNVERIFIED overlays form inputs onto the Deal; AnalysisBody forbids extras."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from deal_engine.analysis.runner import _deal_from_inputs
from deal_engine.analysis.types import AnalysisRecord, AnalysisStatus
from deal_engine.api.app import AnalysisBody, app
from deal_engine.underwrite.provenance import InputStatus


def test_analysis_body_rejects_unknown_fields() -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/v1/analyses",
            json={
                "address": "2877 S Beglis Pkwy, Sulphur, LA 70665",
                "mystery_field": 1,
            },
        )
        assert resp.status_code == 422


def test_deal_from_inputs_marks_form_numbers_asserted_unverified() -> None:
    rec = AnalysisRecord(
        analysis_id="t1",
        status=AnalysisStatus.QUEUED,
        address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        units=120,
        year_built=2006,
        asking_price="5000000",
        current_occupancy="0.78",
        in_place_rent_2br="950",
        created_at="2026-08-15T00:00:00+00:00",
    )
    deal = _deal_from_inputs(rec)
    assert deal.units.status is InputStatus.ASSERTED_UNVERIFIED
    assert deal.year_built.status is InputStatus.ASSERTED_UNVERIFIED
    assert deal.purchase_price.status is InputStatus.ASSERTED_UNVERIFIED
    assert deal.current_occupancy.status is InputStatus.ASSERTED_UNVERIFIED
    assert deal.current_occupancy.value == Decimal("0.78")
    assert deal.in_place_rent_2br.status is InputStatus.ASSERTED_UNVERIFIED
    assert deal.in_place_rent_2br.value == Decimal("950")
    assert deal.units.entered_by == "analyst"
    # Engine default occupancy stays ASSUMED when the form omits it.
    bare = AnalysisRecord(
        analysis_id="t2",
        status=AnalysisStatus.QUEUED,
        address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        created_at="2026-08-15T00:00:00+00:00",
    )
    bare_deal = _deal_from_inputs(bare)
    assert bare_deal.current_occupancy.status is InputStatus.ASSUMED


def test_analysis_form_fields_have_body_fields() -> None:
    """Every named createAnalysis payload key on the analysis form is on AnalysisBody."""
    page = Path("web/src/pages/AnalysisPage.tsx").read_text(encoding="utf-8")
    # The createAnalysis call object literal.
    match = re.search(
        r"api\.createAnalysis\(\{([^}]+)\}\)",
        page,
        flags=re.DOTALL,
    )
    assert match is not None
    block = match.group(1)
    keys = re.findall(r"^\s*([a-z_]+)\s*:", block, flags=re.MULTILINE)
    body_fields = set(AnalysisBody.model_fields)
    missing = [k for k in keys if k not in body_fields]
    assert not missing, f"form fields missing from AnalysisBody: {missing}"
