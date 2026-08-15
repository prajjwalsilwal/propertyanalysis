# SUMMARY

Acceptance suite (`uv run python scripts/check.py`, equivalent to `make check`) includes lint, types, unit/integration, invariants INV-1–10, Sulphur e2e, Monroe replicate, and **`check-live`**. `check-live` is a real-HTTP Sulphur ingest plus **golden-value tests**. It fails if overall completeness is below 0.60, if any layer other than `satellite` is 0.00, if any adapter reports `SUCCESS` with zero rows, or if a golden published value is outside tolerance. A green suite on an empty store is a false pass. Completeness never certifies a run as production-ready: missing `CENSUS_API_KEY`, `HUD_USER_TOKEN`, or `BEA_API_KEY` marks the run `DEGRADED`.

## What works

- **Geo resolver** — Census Geocoder, two-request merge. Sulphur: county `22019`, place `2273640`, CBSA `29340`.
- **Observation store** — PostgreSQL/PostGIS, SQLAlchemy Core upserts. `retrieval_url` and `retrieved_at` required.
- **Statuses** — `SUCCESS`, `BLOCKED_EXTERNAL` (credential missing, endpoint gone, dataset does not exist), `UNFINISHED` (agent did not finish — not a valid stopping state), `FAILED`, plus run-level `DEGRADED` when production credentials are absent.
- **Adapters that parse real payloads:**
  - `census_geocoder` — lat/lon
  - `census_acs` — www2 summary files at county, tract, and 1/3/5-mile rings (centroid-in-ring, area-weighted medians); B25119 owner/renter median income; when `CENSUS_API_KEY` is set, county variables are dual-pathed vs the Census API. Mismatch over 1% is `FAILED`. Invariant: ACS must not exist only at county.
  - `census_pep` — county totals CSV on www2 (annual `POPESTIMATE` plus `ESTIMATESBASE2020`); place 2020 estimates base from `sub-est2024_{state}.csv`; place land area from the 2020 Gazetteer
  - `census_bps` — annual county files; MF *units* series for each year in `BPS_ANNUAL_YEARS` (Calcasieu 2023=456, 2024=532, 2025=20) plus T36M 1008; no disaster-rebuild split in the series
  - `bls_qcew` — own_code=0 NAICS 10 total; own_code=5 private industry detail (incl. NAICS 23 + 2-digit); US000 for LQ denominators
  - `bls_laus` — deterministic series `LAUCN` + 5-digit FIPS + `0000000` + 3-digit measure. Calcasieu rate = `LAUCN220190000000003`. Dash months skipped.
  - `hud_fmr` — HUD USER API when `HUD_USER_TOKEN` is set; otherwise public FY FMR xlsx on huduser.gov
  - `hud_il` — HUD USER API when token set; otherwise public `Section8-FY26.xlsx`; always parses public MTSP income-averaging workbook for 50/60/80% person limits
  - `hud_lihtc` — public zip, no token; 3-mile haversine. HUD CDN needs a Mozilla User-Agent.
  - `fema_nfhl` — layer 28 Flood Hazard Zones
  - `fema_nri` — ArcGIS FeatureServer county scores (not the retired hazards.fema.gov zip)
  - `epa_echo` — raw 3-mile count, major sources (`FacMapIcon` contains `-MJ-`), TRI reporters (`TRIFlag=Y`)
  - `usgs_elevation` — 3DEP feet at the 2020 Gazetteer place centroid
  - `lehd_lodes` — LODES8 WAC + RAC gzip; county `C000` plus CNS01-CNS20 NAICS sectors (jobs at work vs jobs held by residents)
  - `irs_migration` — SOI inflow + outflow; US+foreign totals; `net_migration_returns` / `net_migration_agi`
- **Golden values (check-live)** — Sulphur city and Calcasieu 2020 estimates base, Sulphur land area, Lake Charles HMFA 2BR FMR (exact), QCEW covered employment vs BLS county profile, USGS centroid elevation, BPS T36M = 1008 with 2025 = 20, LIHTC 2BR 60% max rent 1255.5 vs published MTSP.
- **Derived** — renter share and rent burden at county/tract/ring; construction share / permanent base / emp_lq_23 / emp_hhi; CAGRs when PEP years span 5/10; `lihtc_units_within_3mi`; `lihtc_max_rent_{br}br_{ami}` from published MTSP; affordability gap metrics at tract and ring; `supply_pct_renter_stock_t36m` **county-only** (BPS has no ring file); `lihtc_units_per_100_renter_units` at matching rings; `emp_sector_hhi_rac` and `inflow_outflow_job_ratio`. Missing inputs are logged, never written as zero. The text report prints ring tables first, then tract, then county as context. `live_gate` fails if any `acs_*` metric lacks tract or 1/3/5-mile ring rows, or if a derived metric is missing at a geo where all of its same-geo inputs exist.
- **Replicate** — `config/markets/monroe_la.yaml` with zero Python changes.

## BLOCKED_EXTERNAL (valid stopping states)

| Item | Why |
|---|---|
| `hud_usps_vacancy` | Separate HUD USER dataset; not filled from ACS |
| `bea_regional` | `BEA_API_KEY` missing |
| `planetary_computer` | STAC catalog has **no VIIRS / nighttime-lights collection**. Not substituting. Later path only: NASA Black Marble via LAADS DAAC (Earthdata login). Not built. |

## UNFINISHED

None. `census_bps`, `fema_nri`, `irs_migration`, `lehd_lodes`, and `hud_lihtc` are implemented.

Copy `.env.example` to `.env` for HUD/BEA/optional Census API and BLS keys. ACS and PEP run without a Census key via www2 files. FMR runs without a HUD token via the public FY workbook. Missing any of the three production keys still marks the **run** `DEGRADED`.
