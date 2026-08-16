"""Run one analysis: resolve, ingest (degrade per adapter), underwrite, readout."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

from deal_engine.analysis.labels import adapter_label
from deal_engine.analysis.parcel import (
    derived_parcel_observations,
    derived_survey_observations,
    lura_recorded_value,
    parcel_observations,
)
from deal_engine.analysis.store import emit, get_analysis, put_analysis
from deal_engine.analysis.types import AnalysisRecord, AnalysisStatus
from deal_engine.constants import DEFAULT_HOLD_YEARS, DEFAULT_SUBJECT_OCCUPANCY
from deal_engine.errors import RingDataMissingError
from deal_engine.geo.address import normalize_address
from deal_engine.geo.state_fips import state_abbr_from_fips
from deal_engine.markets import list_markets, load_market
from deal_engine.readout.engine import render_readout
from deal_engine.readout.features import FeatureBag
from deal_engine.readout.memo import SEVERITY_RANK, build_memo
from deal_engine.report import require_subject_rings
from deal_engine.underwrite.engine import underwrite
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.provenance import asserted_unverified, assumed, verified
from deal_engine.underwrite.serialize import result_view


def market_id_for_address(address: str) -> str:
    wanted = normalize_address(address)
    for market_id in list_markets():
        market = load_market(market_id)
        if normalize_address(market.seed_address) == wanted:
            return market_id
    return "ad_hoc"


async def run_analysis(
    analysis_id: str,
    *,
    engine: Any | None = None,
    client: Any | None = None,
) -> AnalysisRecord:
    rec = get_analysis(analysis_id)
    if rec is None:
        msg = f"analysis not found: {analysis_id}"
        raise KeyError(msg)
    rec.status = AnalysisStatus.RUNNING
    put_analysis(rec)
    if os.environ.get("DEAL_ENGINE_FAKE_ANALYSIS", "").strip() in {"1", "true", "TRUE"}:
        return _fake_complete(rec)
    try:
        return await _run_live(rec, engine=engine, client=client)
    except RingDataMissingError as exc:
        rec.status = AnalysisStatus.FAILED
        rec.error = str(exc)
        emit(rec, "FAILED", "Ring observations missing for this address", "FAILED", detail=str(exc))
        put_analysis(rec)
        return rec
    except Exception as exc:
        rec.status = AnalysisStatus.FAILED
        rec.error = str(exc)
        emit(rec, "FAILED", "Analysis failed", "FAILED", detail=str(exc))
        put_analysis(rec)
        return rec


async def _run_live(rec: AnalysisRecord, *, engine: Any | None = None, client: Any | None = None) -> AnalysisRecord:
    from deal_engine.ingest import ingest_market
    from deal_engine.report import build_report

    emit(rec, "RESOLVE", "Locating the property", "RUNNING")
    market_id = market_id_for_address(rec.address)
    emit(rec, "RESOLVE", "Locating the property", "SUCCESS")

    def on_event(stage: str, adapter: str, status: str, error: str | None) -> None:
        emit(rec, stage, adapter_label(adapter), status, detail=error)

    summary = await ingest_market(
        market_id, address=rec.address, on_event=on_event, engine=engine, client=client
    )
    emit(rec, "DERIVE", "Computing market indicators", "SUCCESS")
    emit(rec, "SNAPSHOT", "Saving the market picture", "SUCCESS")

    report = await build_report(market_id, engine=engine)
    require_subject_rings(report["observations"], rec.address)

    emit(rec, "UNDERWRITE", "Running the numbers", "RUNNING")
    underwrite_view: dict[str, Any] | None = None
    blocking: list[str] = []
    if rec.units is not None and rec.year_built is not None and rec.asking_price is not None:
        deal = _deal_from_inputs(rec)
        result = underwrite(deal, market_snapshot_address=rec.address)
        underwrite_view = result_view(deal, result)
        blocking = list(result.blocking_unverified)
        emit(rec, "UNDERWRITE", "Running the numbers", "SUCCESS")
    else:
        emit(
            rec,
            "UNDERWRITE",
            "Running the numbers",
            "SUCCESS",
            detail="skipped — units, year built, and asking price unlock the property and financial halves",
        )

    emit(rec, "READOUT", "Writing the report", "RUNNING")
    bag = _bag_from_report(report, rec.address)
    bag = _merge_parcel(bag, rec)
    asking = Decimal(rec.asking_price) if rec.asking_price else None
    readout = render_readout(
        bag,
        deal_units=rec.units,
        year_built=rec.year_built,
        asking_price=asking,
        blocking_unverified=blocking,
        adapter_runs=[
            {"adapter": run.adapter, "status": run.status, "error": run.error, "rows_written": run.rows_written}
            for run in summary.runs
        ],
        **_readout_deal_kwargs(rec),
    )
    rec.result = {
        "analysis_id": rec.analysis_id,
        "address": rec.address,
        "units": rec.units,
        "year_built": rec.year_built,
        "asking_price": rec.asking_price,
        "market_id": market_id,
        "geo": summary.geo,
        "adapter_runs": [
            {"adapter": run.adapter, "status": run.status, "rows_written": run.rows_written, "error": run.error}
            for run in summary.runs
        ],
        "underwrite": underwrite_view,
        "readout": {
            "text": readout.text,
            "sections": readout.sections,
            "sentences": [
                {
                    "rule_code": s.rule_code,
                    "section": s.section,
                    "sentence": s.sentence,
                    "severity": s.severity,
                    "metrics": list(s.metrics),
                }
                for s in readout.sentences
            ],
            "gaps": readout.gaps,
        },
        "observations": report["observations"],
        "verdict": _verdict(underwrite_view, readout.sentences),
        "memo": _memo_payload(
            bag,
            readout,
            asking=asking,
            blocking=blocking,
            adapter_runs=[
                {"adapter": run.adapter, "status": run.status, "error": run.error}
                for run in summary.runs
            ],
            mode=None if underwrite_view is None else str(underwrite_view.get("mode")),
            insurance_absent=_insurance_absent(underwrite_view),
            lura_recorded=lura_recorded_value(rec.parcel_facts),
            purchase_verified=False,
        ),
    }
    _sync_verdict_findings(rec.result)
    rec.status = AnalysisStatus.COMPLETE
    emit(rec, "READOUT", "Writing the report", "SUCCESS")
    emit(rec, "COMPLETE", "Analysis complete", "COMPLETE")
    put_analysis(rec)
    return rec


def _deal_from_inputs(rec: AnalysisRecord) -> Any:
    from datetime import date

    deal = peppermill_deal()
    src = "user analysis input"
    as_of = date(2026, 8, 15)
    entered_by = "analyst"
    updates: dict[str, Any] = {
        "address": verified(rec.address, source=src, as_of=as_of, entered_by=entered_by),
        "market_snapshot_address": rec.address,
        "name": assumed(rec.address),
    }
    if rec.units is not None:
        updates["units"] = asserted_unverified(rec.units, entered_by=entered_by)
    if rec.year_built is not None:
        updates["year_built"] = asserted_unverified(rec.year_built, entered_by=entered_by)
    if rec.asking_price is not None:
        updates["purchase_price"] = asserted_unverified(Decimal(rec.asking_price), entered_by=entered_by)
    if rec.current_occupancy is not None:
        updates["current_occupancy"] = asserted_unverified(
            Decimal(rec.current_occupancy), entered_by=entered_by
        )
    if rec.in_place_rent_2br is not None:
        updates["in_place_rent_2br"] = asserted_unverified(
            Decimal(rec.in_place_rent_2br), entered_by=entered_by
        )
    if rec.hold_years is not None:
        updates["hold_years"] = asserted_unverified(rec.hold_years, entered_by=entered_by)
    return deal.model_copy(update=updates)


def _bag_from_report(report: dict[str, Any], address: str) -> FeatureBag:
    geo = report.get("geo") or {}
    observations = [
        obs
        for obs in report["observations"]
        if obs.get("geo_type") != "ring"
        or normalize_address(str(obs.get("subject_address") or "")) == normalize_address(address)
    ]
    state_fips = str(geo.get("state") or "")
    if not state_fips:
        # Derive from county GEOID when state key is missing.
        county = str(geo.get("county") or _first(observations, "county") or "")
        state_fips = county[:2] if len(county) >= 2 else ""
    return FeatureBag(
        observations,
        subject_address=address,
        tract=str(geo.get("tract") or _first(observations, "tract") or "unknown"),
        county=str(geo.get("county") or _first(observations, "county") or "unknown"),
        ring="1mi",
        state=state_abbr_from_fips(state_fips),
    )


def _first(observations: list[dict[str, Any]], geo_type: str) -> str | None:
    for obs in observations:
        if obs.get("geo_type") == geo_type:
            return str(obs.get("geo_code"))
    return None


def _verdict(underwrite_view: dict[str, Any] | None, sentences: list[Any]) -> dict[str, Any]:
    findings = sorted(
        [{"severity": s.severity, "sentence": s.sentence, "rule_code": s.rule_code} for s in sentences],
        key=lambda row: SEVERITY_RANK.get(row["severity"], 9),
    )[:3]
    if underwrite_view is None:
        return {
            "recommendation": "MARKET HALF ONLY — enter units, year built, and asking price for the property half",
            "mode": "MARKET_ONLY",
            "max_supportable_price": None,
            "blocking_unverified": ["units", "year_built", "asking_price"],
            "findings": findings,
        }
    return {
        "recommendation": underwrite_view["recommendation"],
        "mode": underwrite_view["mode"],
        "max_supportable_price": underwrite_view["max_supportable_price"],
        "blocking_unverified": underwrite_view["blocking_unverified"],
        "findings": findings,
    }


def _memo_payload(
    bag: FeatureBag,
    readout: Any,
    *,
    asking: Decimal | None,
    blocking: list[str],
    adapter_runs: list[dict[str, Any]],
    mode: str | None,
    insurance_absent: bool = True,
    lura_recorded: bool | None = None,
    purchase_verified: bool = False,
) -> dict[str, Any]:
    return build_memo(
        bag=bag,
        fired=list(readout.sentences),
        asking_price=asking,
        blocking_unverified=blocking,
        adapter_runs=adapter_runs,
        gaps=list(readout.gaps),
        mode=mode,
        insurance_absent=insurance_absent,
        lura_recorded=lura_recorded,
        purchase_verified=purchase_verified,
    ).as_dict()


def _sync_verdict_findings(result: dict[str, Any]) -> None:
    memo = result.get("memo") or {}
    verdict = result.get("verdict")
    if isinstance(verdict, dict) and memo.get("findings") is not None:
        verdict["findings"] = list(memo["findings"])


def _insurance_absent(underwrite_view: dict[str, Any] | None) -> bool:
    if underwrite_view is None:
        return True
    inputs = underwrite_view.get("inputs") or {}
    quote = inputs.get("insurance_quote") or {}
    status = str(quote.get("quote_status") or quote.get("status") or "ABSENT")
    return status == "ABSENT"


def _fake_complete(rec: AnalysisRecord) -> AnalysisRecord:
    emit(rec, "RESOLVE", "Locating the property", "SUCCESS")
    emit(rec, "INGEST_CENSUS_ACS", "Pulling census data", "SUCCESS")
    emit(rec, "INGEST_FEMA_NFHL", "Checking flood maps", "SUCCESS")
    emit(rec, "INGEST_BEA_REGIONAL", "Pulling income data", "BLOCKED_EXTERNAL", detail="BEA_API_KEY missing")
    emit(rec, "DERIVE", "Computing market indicators", "SUCCESS")
    emit(rec, "SNAPSHOT", "Saving the market picture", "SUCCESS")
    emit(rec, "UNDERWRITE", "Running the numbers", "SUCCESS")
    blocking = ["current_egi", "opex_line_items", "current_occupancy"]
    from deal_engine.readout.engine import FeatureBag as Bag

    bag = Bag(
        [
            {
                "metric_code": "acs_renter_occupied",
                "geo_type": "tract",
                "geo_code": "22019003300",
                "value": "782",
                "moe": "120",
                "vintage": "acs5_2023",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/programs-surveys/acs/",
                "source_code": "census_acs",
                "subject_address": rec.address,
            },
            {
                "metric_code": "acs_median_hh_income_renter",
                "geo_type": "ring",
                "geo_code": "1mi",
                "value": "32000",
                "moe": "2100",
                "vintage": "acs5_2023",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/programs-surveys/acs/",
                "source_code": "census_acs",
                "subject_address": rec.address,
            },
            {
                "metric_code": "acs_median_gross_rent",
                "geo_type": "ring",
                "geo_code": "1mi",
                "value": "900",
                "moe": "40",
                "vintage": "acs5_2023",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/programs-surveys/acs/",
                "source_code": "census_acs",
                "subject_address": rec.address,
            },
            {
                "metric_code": "flood_sfha",
                "geo_type": "block",
                "geo_code": "x",
                "value": "F",
                "moe": None,
                "vintage": "nfhl",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://hazards.fema.gov/",
                "source_code": "fema_nfhl",
                "subject_address": rec.address,
            },
            {
                "metric_code": "hud_fmr_2br",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "1096",
                "moe": None,
                "vintage": "fy2026",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www.huduser.gov/portal/datasets/fmr.html",
                "source_code": "hud_fmr",
                "subject_address": rec.address,
            },
            {
                "metric_code": "lihtc_max_rent_2br_60",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "980",
                "moe": None,
                "vintage": "fy2026",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www.huduser.gov/portal/datasets/il.html",
                "source_code": "hud_il",
                "subject_address": rec.address,
            },
            {
                "metric_code": "pep_population",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "210000",
                "moe": None,
                "vintage": "2022",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://api.census.gov/data/2022/pep/population",
                "source_code": "census_pep",
                "subject_address": rec.address,
            },
            {
                "metric_code": "pep_population",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "211500",
                "moe": None,
                "vintage": "2023",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://api.census.gov/data/2023/pep/population",
                "source_code": "census_pep",
                "subject_address": rec.address,
            },
            {
                "metric_code": "bps_mf_units",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "120",
                "moe": None,
                "vintage": "2022",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/econ/bps/",
                "source_code": "census_bps",
                "subject_address": rec.address,
            },
            {
                "metric_code": "bps_mf_units",
                "geo_type": "county",
                "geo_code": "22019",
                "value": "90",
                "moe": None,
                "vintage": "2023",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/econ/bps/",
                "source_code": "census_bps",
                "subject_address": rec.address,
            },
        ],
        subject_address=rec.address,
        tract="22019003300",
        county="22019",
    )
    bag = _merge_parcel(bag, rec)
    asking = Decimal(rec.asking_price) if rec.asking_price else None
    readout = render_readout(
        bag,
        deal_units=rec.units,
        year_built=rec.year_built,
        asking_price=asking,
        blocking_unverified=blocking if rec.units else ["units", "year_built", "asking_price"],
        adapter_runs=[
            {"adapter": "bea_regional", "status": "BLOCKED_EXTERNAL", "error": "BEA_API_KEY missing"},
        ],
        **_readout_deal_kwargs(rec),
    )
    rec.result = {
        "analysis_id": rec.analysis_id,
        "address": rec.address,
        "units": rec.units,
        "year_built": rec.year_built,
        "asking_price": rec.asking_price,
        "adapter_runs": [
            {"adapter": "census_acs", "status": "SUCCESS", "rows_written": 1, "error": None},
            {"adapter": "bea_regional", "status": "BLOCKED_EXTERNAL", "rows_written": 0, "error": "BEA_API_KEY missing"},
        ],
        "underwrite": {
            "mode": "INDICATIVE_ONLY",
            "max_supportable_price": None,
            "blocking_unverified": blocking,
            "recommendation": "WATCH (MIXED — 3 of 14 inputs verified)",
            "inputs": {
                "purchase_price": {
                    "value": rec.asking_price,
                    "status": "ASSUMED",
                    "source": None,
                    "as_of": None,
                }
            },
        }
        if rec.units
        else None,
        "readout": {
            "text": readout.text,
            "sections": readout.sections,
            "sentences": [
                {
                    "rule_code": s.rule_code,
                    "section": s.section,
                    "sentence": s.sentence,
                    "severity": s.severity,
                    "metrics": list(s.metrics),
                }
                for s in readout.sentences
            ],
            "gaps": readout.gaps,
        },
        "observations": bag.rows,
        "verdict": {
            "recommendation": "WATCH (MIXED — 3 of 14 inputs verified)",
            "mode": "INDICATIVE_ONLY" if rec.units else "MARKET_ONLY",
            "max_supportable_price": None,
            "blocking_unverified": blocking if rec.units else ["units", "year_built", "asking_price"],
            "findings": [
                {"severity": s.severity, "sentence": s.sentence, "rule_code": s.rule_code}
                for s in readout.sentences[:3]
            ],
        },
        "memo": _memo_payload(
            bag,
            readout,
            asking=asking,
            blocking=blocking if rec.units else ["units", "year_built", "asking_price"],
            adapter_runs=[{"adapter": "bea_regional", "status": "BLOCKED_EXTERNAL", "error": "BEA_API_KEY missing"}],
            mode="INDICATIVE_ONLY" if rec.units else "MARKET_ONLY",
            insurance_absent=True,
            lura_recorded=lura_recorded_value(rec.parcel_facts),
            purchase_verified=False,
        ),
    }
    _sync_verdict_findings(rec.result)
    rec.status = AnalysisStatus.COMPLETE
    emit(rec, "READOUT", "Writing the report", "SUCCESS")
    emit(rec, "COMPLETE", "Analysis complete", "COMPLETE")
    put_analysis(rec)
    return rec


def refresh_readout(rec: AnalysisRecord) -> AnalysisRecord:
    if rec.result is None:
        put_analysis(rec)
        return rec
    asking = Decimal(rec.asking_price) if rec.asking_price else None
    base = [row for row in rec.result.get("observations") or [] if row.get("source_code") != "parcel_manual"]
    tract = next((str(row["geo_code"]) for row in base if row.get("geo_type") == "tract"), "unknown")
    county = next((str(row["geo_code"]) for row in base if row.get("geo_type") == "county"), "unknown")
    state_fips = next(
        (str(row["geo_code"]) for row in base if row.get("geo_type") == "state"),
        county[:2] if len(county) >= 2 else "",
    )
    bag = FeatureBag(
        base,
        subject_address=rec.address,
        tract=tract,
        county=county,
        state=state_abbr_from_fips(state_fips),
    )
    bag = _merge_parcel(bag, rec)
    blocking = list((rec.result.get("verdict") or {}).get("blocking_unverified") or [])
    adapter_runs = list(rec.result.get("adapter_runs") or [])
    readout = render_readout(
        bag,
        deal_units=rec.units,
        year_built=rec.year_built,
        asking_price=asking,
        blocking_unverified=blocking,
        adapter_runs=adapter_runs,
        **_readout_deal_kwargs(rec),
    )
    rec.result["observations"] = bag.rows
    rec.result["parcel_facts"] = rec.parcel_facts
    rec.result["comps"] = rec.comps
    rec.result["comp_surveys"] = rec.comp_surveys
    rec.result["readout"] = {
        "text": readout.text,
        "sections": readout.sections,
        "sentences": [
            {
                "rule_code": s.rule_code,
                "section": s.section,
                "sentence": s.sentence,
                "severity": s.severity,
                "metrics": list(s.metrics),
            }
            for s in readout.sentences
        ],
        "gaps": readout.gaps,
    }
    rec.result["memo"] = _memo_payload(
        bag,
        readout,
        asking=asking,
        blocking=blocking,
        adapter_runs=adapter_runs,
        mode=str((rec.result.get("verdict") or {}).get("mode") or ""),
        insurance_absent=_insurance_absent(rec.result.get("underwrite")),
        lura_recorded=lura_recorded_value(rec.parcel_facts),
        purchase_verified=False,
    )
    _sync_verdict_findings(rec.result)
    put_analysis(rec)
    return rec


def _merge_parcel(bag: FeatureBag, rec: AnalysisRecord) -> FeatureBag:
    asking = Decimal(rec.asking_price) if rec.asking_price else None
    extra = parcel_observations(rec.parcel_facts, subject_address=rec.address)
    extra.extend(
        derived_parcel_observations(
            rec.parcel_facts,
            rec.comps,
            asking_price=asking,
            units=rec.units,
            subject_address=rec.address,
        )
    )
    extra.extend(
        derived_survey_observations(
            rec.comp_surveys,
            in_place_rent_2br=_optional_decimal(rec.in_place_rent_2br),
            subject_address=rec.address,
        )
    )
    bag.rows = [row for row in bag.rows if row.get("source_code") != "parcel_manual"]
    bag.rows.extend(extra)
    bag.reindex()
    return bag


def _optional_decimal(raw: str | None) -> Decimal | None:
    if raw is None or raw == "":
        return None
    return Decimal(raw)


def _readout_deal_kwargs(rec: AnalysisRecord) -> dict[str, Any]:
    occupancy = _optional_decimal(rec.current_occupancy)
    if occupancy is None:
        occupancy = Decimal(DEFAULT_SUBJECT_OCCUPANCY)
    hold = rec.hold_years if rec.hold_years is not None else DEFAULT_HOLD_YEARS
    return {
        "hold_years": hold,
        "current_occupancy": occupancy,
        "in_place_rent_2br": _optional_decimal(rec.in_place_rent_2br),
    }
