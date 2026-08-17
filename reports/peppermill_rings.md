# Peppermill ring table

- **Requested subject:** 2877 S Beglis Pkwy, Sulphur, LA 70665
- **subject_address rings were computed for:** MISSING — local `market.snapshot` is empty. On-disk extracts (`reports/sulphur.json`, `reports/sulphur_rings_dump.json`) were retrieved 2026-08-15 07:32Z against **500 N Huntington Ave, Sulphur, LA 70663** (geocoder URL and block `220190028001011`, tract **22019002800**). They are not Beglis rings.
- **Beglis tract (Census Geocoder, this engine):** `22019003300`. Tract column uses this code only. Tract ACS rows are the published ACS 5-year values for tract 33 (stored for every county tract); they are not ring-apportioned and do not depend on the Huntington subject.
- **County:** Calcasieu Parish `22019` (parish-wide; not a substitute for rings).

Ring cells below are **MISSING**. The dump *does* contain 1/3/5-mile ACS rings, but those rings are Huntington-centered. They are not copied here and county values are not copied into them.

| metric | 1 mile | 3 mile | 5 mile | tract 22019003300 | county 22019 |
|---|---|---|---|---|---|
| acs_median_gross_rent | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 1225 | 1096 |
| acs_median_hh_income_renter | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 23632 | 38697 |
| renter_share | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 0.3119 | 0.2776 |
| rent_burden_gt30 | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 0.837 | 0.5084 |
| rent_burden_gt50 | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 0.5903 | 0.2976 |
| acs_renter_occupied | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 782 | 21371 |
| affordable_rent_30pct_renter_median | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 590.8 | 967.425 |
| rent_to_income_gap | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 634.2 | 128.575 |
| rent_ceiling_headroom | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 30.5 | 159.5 |
| renter_income_as_pct_ami | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | MISSING — dump rings are Huntington-centered, not Beglis | 0.2541 | 0.4161 |
| lihtc_units | MISSING — no `lihtc_units` ring row; dump has legacy `lihtc_units_3mi` on Huntington block 220190028001011 (584), not copied | MISSING — same | MISSING — same | MISSING — no subject-tract `lihtc_units` | MISSING — no county `lihtc_units` (legacy `lihtc_units_within_3mi`=584 is a 3-mile count around Huntington, not parish inventory) |
| lihtc_units_per_100_renter_units | MISSING — requires ring `lihtc_units` / ring `acs_renter_occupied`; neither Beglis ring exists in store | MISSING — same | MISSING — same | MISSING — no tract `lihtc_units` | MISSING — no county `lihtc_units` |

Vintage for tract/county ACS and derived affordability rows: `acs5_2023` / derived from that vintage, source `reports/sulphur_rings_dump.json`.

## lihtc_max_rent_2br_60 (county 22019)

MISSING — not present in `reports/sulphur.json` or `reports/sulphur_rings_dump.json` (those extracts predate the MTSP-derived metric). Not filled from another geography.

## pep_population series (county 22019)

Parish-wide PEP; does not depend on subject pin. From `reports/sulphur.json` (retrieved 2026-08-15, Census `co-est2024-alldata.csv`).

| period_start | period_end | vintage | value |
|---|---|---|---|
| 2020-01-01 | 2020-12-31 | 2020 | 216493 |
| 2021-01-01 | 2021-12-31 | 2021 | 204947 |
| 2022-01-01 | 2022-12-31 | 2022 | 202664 |
| 2023-01-01 | 2023-12-31 | 2023 | 204474 |
| 2024-01-01 | 2024-12-31 | 2024 | 206861 |

2020 Census estimates base on the same extract: 216785 (`pep_estimates_base_2020`).

## bps_mf_units annual series (county 22019)

Parish-wide BPS; does not depend on subject pin.

| year | value | source |
|---|---|---|
| 2023 | MISSING — `reports/sulphur.json` stores only the latest annual row, not the 2023 file | |
| 2024 | MISSING — same extract has no 2024 `bps_mf_units` row | |
| 2025 | 20 | `reports/sulphur.json`, vintage 2025, `https://www2.census.gov/econ/bps/County/co2025a.txt` |

Related metric on that extract (not annual `bps_mf_units`): `bps_mf_units_t36m` = 1008 for 2023-01-01–2025-12-31.
