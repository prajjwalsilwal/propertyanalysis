"""Each narrative rule fires on its condition and never on the inverse."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.readout.engine import FeatureBag, render_readout
from deal_engine.readout.rules import RULES, fire_rules


def _bag(**metrics: object) -> FeatureBag:
    rows = []
    for key, value in metrics.items():
        metric, geo_type, geo_code = key.split("|")
        moe = None
        vintage = "acs5_2023"
        if isinstance(value, tuple):
            amount = value[0]
            if len(value) > 1:
                moe = value[1]
            if len(value) > 2:
                vintage = str(value[2])
        else:
            amount = value
        rows.append(
            {
                "metric_code": metric,
                "geo_type": geo_type,
                "geo_code": geo_code,
                "value": str(amount) if amount is not None else None,
                "moe": None if moe is None else str(moe),
                "vintage": vintage,
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": "https://www2.census.gov/x",
                "source_code": "census_acs",
                "subject_address": "2877 S Beglis Pkwy, Sulphur, LA 70665",
            }
        )
    return FeatureBag(
        rows,
        subject_address="2877 S Beglis Pkwy, Sulphur, LA 70665",
        tract="22019003300",
        county="22019",
        ring="1mi",
    )


def _fired(code: str, bag: FeatureBag) -> list[str]:
    return [item.sentence for item in fire_rules(bag) if item.rule_code == code]


def test_affordability_gap_positive_fires_and_inverse_does_not() -> None:
    tight = _bag(**{"rent_to_income_gap|ring|1mi": "100", "acs_median_hh_income_renter|ring|1mi": "24000"})
    headroom = _bag(**{"rent_to_income_gap|ring|1mi": "-50", "acs_median_hh_income_renter|ring|1mi": "40000"})
    assert _fired("affordability_no_headroom", tight)
    assert not _fired("affordability_no_headroom", headroom)
    assert _fired("affordability_headroom", headroom)
    assert not _fired("affordability_headroom", tight)


def test_voucher_pattern_requires_all_three_and_significance() -> None:
    pattern = _bag(
        **{
            "acs_median_gross_rent|ring|1mi": ("1200", "10"),
            "acs_median_gross_rent|county|22019": ("900", "10"),
            "acs_median_hh_income_renter|ring|1mi": ("20000", "100"),
            "acs_median_hh_income_renter|county|22019": ("40000", "100"),
            "rent_burden_gt50|ring|1mi": "0.50",
        }
    )
    overlap = _bag(
        **{
            "acs_median_gross_rent|ring|1mi": ("1000", "200"),
            "acs_median_gross_rent|county|22019": ("1096", "200"),
            "acs_median_hh_income_renter|ring|1mi": ("38000", "5000"),
            "acs_median_hh_income_renter|county|22019": ("38697", "5000"),
            "rent_burden_gt50|ring|1mi": "0.50",
        }
    )
    assert _fired("voucher_concentration_pattern", pattern)
    assert "VERIFY" in _fired("voucher_concentration_pattern", pattern)[0]
    assert not _fired("voucher_concentration_pattern", overlap)


def test_lihtc_ceiling_above_and_near_market() -> None:
    above = _bag(
        **{
            "lihtc_max_rent_2br_60|county|22019": "1255.5",
            "acs_median_gross_rent|ring|1mi": "900",
        }
    )
    near = _bag(
        **{
            "lihtc_max_rent_2br_60|county|22019": "1000",
            "acs_median_gross_rent|ring|1mi": "980",
        }
    )
    assert _fired("lihtc_ceiling_above_market", above)
    assert not _fired("lihtc_ceiling_above_market", near)
    assert _fired("lihtc_ceiling_near_market", near)
    assert not _fired("lihtc_ceiling_near_market", above)


def test_lihtc_concentration() -> None:
    dense = _bag(**{"lihtc_units_per_100_renter_units|ring|1mi": "30"})
    sparse = _bag(**{"lihtc_units_per_100_renter_units|ring|1mi": "5"})
    assert _fired("lihtc_sets_price", dense)
    assert not _fired("lihtc_sets_price", sparse)


def test_supply_permitting_drop_and_t36m_share() -> None:
    drop = _bag(
        **{
            "bps_mf_units|county|22019": ("20", None, "2025"),
        }
    )
    drop.rows.append(
        {
            "metric_code": "bps_mf_units",
            "geo_type": "county",
            "geo_code": "22019",
            "value": "532",
            "moe": None,
            "vintage": "2024",
            "retrieved_at": "2026-08-15T00:00:00+00:00",
            "retrieval_url": "https://www2.census.gov/econ/bps/County/co2024a.txt",
            "source_code": "census_bps",
            "subject_address": None,
        }
    )
    drop.rows.append(
        {
            "metric_code": "bps_mf_units",
            "geo_type": "county",
            "geo_code": "22019",
            "value": "456",
            "moe": None,
            "vintage": "2023",
            "retrieved_at": "2026-08-15T00:00:00+00:00",
            "retrieval_url": "https://www2.census.gov/econ/bps/County/co2023a.txt",
            "source_code": "census_bps",
            "subject_address": None,
        }
    )
    drop.reindex()
    assert _fired("permitting_collapsed", drop)
    share = _bag(
        **{
            "bps_mf_units_t36m|county|22019": "1008",
            "acs_renter_occupied|county|22019": "21371",
        }
    )
    assert _fired("recent_deliveries_are_competition", share)
    thin = _bag(
        **{
            "bps_mf_units_t36m|county|22019": "10",
            "acs_renter_occupied|county|22019": "21371",
        }
    )
    assert not _fired("recent_deliveries_are_competition", thin)


def test_construction_share_and_scale() -> None:
    heavy = _bag(**{"emp_construction_share|county|22019": "0.12"})
    light = _bag(**{"emp_construction_share|county|22019": "0.03"})
    assert _fired("construction_share_high", heavy)
    assert not _fired("construction_share_high", light)
    big = _bag(**{"acs_renter_occupied|tract|22019003300": "782"})
    sentences = fire_rules(big, deal_units=120)
    assert any(item.rule_code == "tract_scale" for item in sentences)
    small = fire_rules(big, deal_units=10)
    assert not any(item.rule_code == "tract_scale" for item in small)


def test_flood_and_code_cycle() -> None:
    dry = _bag(**{"flood_sfha|block|x": "F"})
    wet = _bag(**{"flood_sfha|block|x": "T"})
    assert "not in" in _fired("flood_not_sfha", dry)[0].lower()
    assert not _fired("flood_not_sfha", wet)
    assert "mandatory" in _fired("flood_in_sfha", wet)[0].lower()
    assert not _fired("flood_in_sfha", dry)
    la = fire_rules(dry, year_built=2006)
    assert any(item.rule_code == "la_code_cycle" for item in la)
    older = fire_rules(dry, year_built=1995)
    assert not any(item.rule_code == "la_code_cycle" for item in older)


def test_pep_recovery_and_hhi_and_basis() -> None:
    recover = _bag(
        **{
            "pep_population|county|22019": ("216493", None, "2020"),
        }
    )
    recover.rows.extend(
        [
            {**recover.rows[0], "value": "204947", "vintage": "2021"},
            {**recover.rows[0], "value": "202664", "vintage": "2022"},
            {**recover.rows[0], "value": "204474", "vintage": "2023"},
            {**recover.rows[0], "value": "206861", "vintage": "2024"},
        ]
    )
    recover.reindex()
    assert _fired("pep_recovery_not_growth", recover)
    growth = _bag(
        **{
            "pep_population|county|22019": ("100", None, "2020"),
        }
    )
    growth.rows.extend(
        [
            {**growth.rows[0], "value": "110", "vintage": "2021"},
            {**growth.rows[0], "value": "120", "vintage": "2022"},
            {**growth.rows[0], "value": "130", "vintage": "2023"},
        ]
    )
    growth.reindex()
    assert not _fired("pep_recovery_not_growth", growth)
    concentrated = _bag(
        **{
            "emp_hhi|county|22019": "4000",
            "emp_hhi_peer_75th|county|22019": "2500",
            "emp_top_sector|county|22019": "manufacturing",
            "emp_top_sector_share|county|22019": "0.22",
        }
    )
    diversified = _bag(**{"emp_hhi|county|22019": "1200", "emp_hhi_peer_75th|county|22019": "2500"})
    assert _fired("emp_hhi_concentrated", concentrated)
    assert not _fired("emp_hhi_concentrated", diversified)
    cheap = _bag(**{"regional_replacement_cost_per_unit|county|22019": "180000"})
    assert fire_rules(cheap, deal_units=120, asking_price=Decimal("5000000"))
    assert any(item.rule_code == "basis_below_replacement" for item in fire_rules(cheap, deal_units=120, asking_price=Decimal("5000000")))
    expensive = fire_rules(cheap, deal_units=120, asking_price=Decimal("20000000"))
    assert not any(item.rule_code == "basis_below_replacement" for item in expensive)
    old = fire_rules(_bag(), year_built=1990)
    assert any(item.rule_code == "systems_past_life" for item in old)
    new = fire_rules(_bag(), year_built=2020)
    assert not any(item.rule_code == "systems_past_life" for item in new)


def test_missing_inputs_become_named_gaps() -> None:
    bag = _bag()
    result = render_readout(bag, deal_units=120, year_built=2006, asking_price=Decimal("5000000"))
    gap_text = result.sections["9"]
    required = {metric for rule in RULES for metric in rule.required}
    for metric in required:
        assert metric in gap_text or any(
            metric.split("_")[0] in gap_text for _ in [0]
        )
    assert "rent_to_income_gap" in gap_text


def test_narrative_numbers_exist_in_feature_store() -> None:
    bag = _bag(
        **{
            "rent_to_income_gap|ring|1mi": "443",
            "acs_median_hh_income_renter|ring|1mi": "19680",
        }
    )
    result = render_readout(bag)
    for sentence in result.sentences:
        for number in sentence.cited_values:
            assert any(str(obs["value"]) == str(number) or abs(Decimal(str(obs["value"])) - Decimal(str(number))) < Decimal("0.02") for obs in bag.rows if obs["value"])


def test_determinism_byte_identical() -> None:
    bag = _bag(**{"rent_to_income_gap|ring|1mi": "100", "acs_median_hh_income_renter|ring|1mi": "24000"})
    a = render_readout(bag).text
    b = render_readout(bag).text
    assert a == b


def test_fact_renter_income_names_1mi_when_present() -> None:
    bag = _bag(**{"acs_median_hh_income_renter|ring|1mi": "32000"})
    fired = fire_rules(bag)
    sentences = [item.sentence for item in fired if item.rule_code == "fact_renter_income"]
    assert sentences
    assert "32000" in sentences[0] or "32,000" in sentences[0]
    assert "1-mile" in sentences[0] or "1mi" in sentences[0]
    assert "tract" not in sentences[0]


def test_fact_renter_income_names_tract_and_does_not_pretend_1mi() -> None:
    bag = _bag(**{"acs_median_hh_income_renter|tract|22019003300": "35000"})
    fired = fire_rules(bag)
    sentences = [item.sentence for item in fired if item.rule_code == "fact_renter_income"]
    assert sentences
    assert "tract" in sentences[0]
    assert "1-mile" not in sentences[0] and "1mi" not in sentences[0]
    result = render_readout(bag)
    assert result.sections["3"] != "not available — no rule fired and no inputs present"
    assert "35000" in result.sections["3"] or "35,000" in result.sections["3"]


def test_qct_and_dda_are_high() -> None:
    bag = _bag(**{"hud_qct|tract|22019003300": "1", "hud_dda|tract|22019003300": "1"})
    fired = {item.rule_code: item for item in fire_rules(bag)}
    assert fired["hud_qct"].severity == "HIGH"
    assert fired["hud_dda"].severity == "HIGH"


def test_hurricane_eal_code_era_is_critical() -> None:
    bag = _bag(**{"nri_hurricane_eal|county|22019": "12000000"})
    fired = fire_rules(bag, year_built=2006)
    item = next(row for row in fired if row.rule_code == "hurricane_eal_code_era")
    assert item.severity == "CRITICAL"


def test_pipeline_3mi_is_high() -> None:
    bag = _bag(**{"lihtc_pipeline_units_3mi|ring|3mi": "80"})
    fired = fire_rules(bag)
    item = next(row for row in fired if row.rule_code == "lihtc_pipeline_3mi")
    assert item.severity == "HIGH"


def test_fact_rent_vs_affordability_only_when_gap_missing() -> None:
    same_geo = _bag(
        **{
            "acs_median_gross_rent|ring|1mi": "900",
            "acs_median_hh_income_renter|ring|1mi": "36000",
            "hud_fmr_2br|county|22019": "1100",
        }
    )
    with_gap = _bag(
        **{
            "acs_median_gross_rent|ring|1mi": "900",
            "acs_median_hh_income_renter|ring|1mi": "36000",
            "rent_to_income_gap|ring|1mi": "-50",
            "hud_fmr_2br|county|22019": "1100",
        }
    )
    facts = [item.rule_code for item in fire_rules(same_geo)]
    assert "fact_rent_vs_affordability" in facts
    assert "fact_rent_vs_affordability" not in [item.rule_code for item in fire_rules(with_gap)]
    sentence = next(item.sentence for item in fire_rules(same_geo) if item.rule_code == "fact_rent_vs_affordability")
    assert "900" in sentence
    assert "1-mile" in sentence or "1mi" in sentence
    result = render_readout(same_geo)
    assert result.sections["4"] != "not available — no rule fired and no inputs present"


def test_voucher_sentence_includes_chas_when_present() -> None:
    pattern = _bag(
        **{
            "acs_median_gross_rent|ring|1mi": ("1200", "10"),
            "acs_median_gross_rent|county|22019": ("900", "10"),
            "acs_median_hh_income_renter|ring|1mi": ("20000", "100"),
            "acs_median_hh_income_renter|county|22019": ("40000", "100"),
            "rent_burden_gt50|ring|1mi": "0.50",
            "chas_renter_eli_burden_gt30|tract|22019003300": "0.65",
        }
    )
    sentence = _fired("voucher_concentration_pattern", pattern)[0]
    assert "CHAS" in sentence
    assert "corroboration" in sentence
    chas_only = _bag(**{"chas_renter_eli_burden_gt30|tract|22019003300": "0.65"})
    assert not _fired("voucher_concentration_pattern", chas_only)


def test_subsidy_expiring_in_hold_high() -> None:
    bag = _bag(**{"units_expiring_within_5yr|ring|3mi": "40"})
    bag.rows[0]["value_text"] = '{"earliest_expiration": "2028-01-15"}'
    bag.reindex()
    assert fire_rules(bag, hold_years=5)
    assert any(item.rule_code == "subsidy_expiring_in_hold" and item.severity == "HIGH" for item in fire_rules(bag))
    none = _bag(**{"units_expiring_within_5yr|ring|3mi": "0"})
    assert not _fired("subsidy_expiring_in_hold", none)


def test_comp_occupancy_gap_high_over_eight_points() -> None:
    wide = _bag(**{"comp_occupancy_median|parcel|subject": "0.90"})
    tight = _bag(**{"comp_occupancy_median|parcel|subject": "0.82"})
    fired = fire_rules(wide, current_occupancy=Decimal("0.78"))
    assert any(item.rule_code == "comp_occupancy_gap" and item.severity == "HIGH" for item in fired)
    assert not any(item.rule_code == "comp_occupancy_gap" for item in fire_rules(tight, current_occupancy=Decimal("0.78")))

