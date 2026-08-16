from __future__ import annotations

from deal_engine.report import render_report_text


def _obs(
    metric: str, geo_type: str, geo_code: str, value: str, *, subject_address: str | None = None
) -> dict[str, str | None]:
    return {
        "metric_code": metric,
        "geo_type": geo_type,
        "geo_code": geo_code,
        "value": value,
        "value_text": None,
        "source_code": "census_acs",
        "retrieved_at": "2026-08-15T00:00:00+00:00",
        "retrieval_url": "https://www2.census.gov/programs-surveys/acs/summary_file/2023/x",
        "subject_address": subject_address,
    }


def test_render_report_text_emits_ring_tables_before_county() -> None:
    report = {
        "market_id": "sulphur_la",
        "subject_address": "2877 S Beglis Pkwy, Sulphur, LA 70665",
        "run_status": "SUCCESS",
        "missing_credentials": [],
        "completeness": {
            "overall_fraction": 1.0,
            "populated_metrics": 1,
            "declared_metrics": 1,
            "layers": {"census": {"fraction": 1.0, "populated_metrics": 1, "declared_metrics": 1}},
        },
        "adapter_runs": [],
        "observations": [
            _obs("acs_median_gross_rent", "county", "22019", "900"),
            _obs("acs_median_gross_rent", "tract", "22019003300", "850"),
            _obs("acs_median_gross_rent", "ring", "1mi", "800", subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665"),
            _obs("acs_median_gross_rent", "ring", "3mi", "820", subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665"),
            _obs("acs_median_gross_rent", "ring", "5mi", "840", subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665"),
        ],
    }
    text = render_report_text(report, discrepancies="(none)")
    ring_pos = text.index("RING TABLES")
    tract_pos = text.index("TRACT TABLE")
    county_pos = text.index("COUNTY CONTEXT")
    assert ring_pos < tract_pos < county_pos
    assert "ring:1mi" in text
    assert "ring:3mi" in text
    assert "ring:5mi" in text
    assert "acs_median_gross_rent" in text
    assert "2877 S Beglis Pkwy" in text
