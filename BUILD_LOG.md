# BUILD LOG — append-only. Every loop iteration: failure, hypothesis, change, outcome.

## 2026-08-15 — start

Workspace empty. Installed uv, pinned CPython 3.12, created `feat/deal-engine`.

Census Geocoder confirmed with a live request for 500 N Huntington Ave, Sulphur, LA 70663:
- Default payload includes state/county/place/tract/block, NOT CBSA/ZCTA/school district.
- Adding `layers=Metropolitan Statistical Areas,2020 Census ZIP Code Tabulation Areas,Unified School Districts` returns CBSA 29340, ZCTA 70663, school district 2200330.
- Hypothesis: two-request merge is required. Implemented that in `geo/resolver.py`.

Docker Desktop was stopped. Started it for PostGIS testcontainers.

## 2026-08-15 — make check green

`uv run python scripts/check.py` passed: lint, types, unit+integration, invariants, e2e sulphur, replicate monroe.

Added geocoder/ACS/PEP/QCEW/USGS/NFHL/ECHO adapters with fixture tests. Remaining catalog slots registered as honest BLOCKED adapters (no fabricated numbers). Planetary Computer STAC has no VIIRS collection — BLOCKED.

Completeness now counts missing adapters as gaps. INV-7 baseline: 8 test files, 75 assertions.


`uv run ruff check` and `mypy --strict src` clean. 15 unit/static tests passed. Docker daemon is up. Next: PostGIS integration, e2e, replicate. Catch-all respx 404 so unmocked adapter HTTP is BLOCKED rather than an uncaught mock error.

## 2026-08-15 — split BLOCKED, finish five adapters, check-live

**Failure / hole:** mocked e2e could pass with ~empty observations. `BLOCKED` mixed "I didn't finish" with "source does not exist."

**Corrections applied:**
- Statuses are `SUCCESS | BLOCKED_EXTERNAL | UNFINISHED | FAILED`. Credentials and missing datasets are `BLOCKED_EXTERNAL`. `UNFINISHED` is not a stopping state.
- `bls_laus` series IDs: `LAUCN` + county FIPS + `0000000` + 3-digit measure. Calcasieu rate `LAUCN220190000000003`. Dash months skipped.
- Completed `census_bps` (annual comma files, MF + T36M), `fema_nri` (ArcGIS FeatureServer; old zip 301), `irs_migration` (inflow2223 US+foreign total row), `lehd_lodes` (gzip WAC `C000` county filter), `hud_lihtc` (zip + 3-mile haversine; Mozilla UA).
- `epa_echo` emits raw count, major sources (`-MJ-` in `FacMapIcon`), TRI reporters. Raw count kept as its own metric.
- `planetary_computer` stays `BLOCKED_EXTERNAL`. No Black Marble substitute.
- Census API without a key returns HTML "Missing Key" with HTTP 200. ACS uses www2 summary files when no key. PEP uses www2 county CSV.
- `check-live` target: live Sulphur ingest; fail if overall < 0.60, if any non-satellite layer is 0.00, or SUCCESS with zero rows. Included in `make check`.
- INV-7 baseline raised to 10 files / 104 asserts. INV-10 unchanged.

**Unit outcome:** 28 passed after fixing LAUS series width (measure is three digits, not two).
**E2E outcome:** first run 0.4754 because ACS smoke treated the www2 directory HTML as a missing-key page. Smoke HTML check is API-host only. E2E then green including the 0.60 gate on fixtures.

**check-live:** first live run failed `layer hud completeness is 0.0`. LIHTCPUB.zip contains `LIHTCPUB.DBF` / `.ACCDB`, not CSV. Added a dBase III reader. Second live run passed in 37s.

## 2026-08-15 — golden values, DEGRADED, dual-path ACS

**Constraint:** no new adapters. Validation only. Golden tests cite primary sources; parser bugs are fixed, tolerance is not widened.

**Lookups (2026-08-15):**
- PEP `ESTIMATESBASE2020`: Sulphur city 21826 (`sub-est2024_22.csv` SUMLEV 162); Calcasieu 216785 (`co-est2024-alldata.csv`).
- Gazetteer GEOID 2273640 `ALAND_SQMI=11.219`, centroid 30.229792, -93.356343.
- HUD FY26 FMR xlsx Lake Charles HMFA 2BR = 1217 (exact).
- QCEW 2025Q4 area CSV Calcasieu NAICS 10 month3 = 89107 vs BLS Table 1 89.1 thousand = 89100.
- USGS EPQS at gazetteer centroid = 14.7727 ft.

**Changes:** extend `census_pep` (2020 base, place, land area), `hud_fmr` public xlsx fallback, `usgs_elevation` at place centroid, QCEW vintage 2025Q4, ACS always stores www2 and diffs the API when keyed (mismatch → FAILED + `DISCREPANCIES.md`), run-level `DEGRADED` when the production credential trio is missing. INV-7 baseline 11 files / 134 asserts.

## 2026-08-15 — QCEW detail, ACS tract/rings, IRS net, HUD IL workbook

**Focus:** resolution and derived metrics, not new adapters.

**QCEW:** own_code=0 remains total covered employment (golden). own_code=5 supplies NAICS 23 + 2-digit rows; US000 supplies LQ denominators. Unblocks emp_construction_share, emp_permanent_base, emp_lq_23, emp_hhi.

**ACS:** county + tract + 1/3/5-mile rings (centroid-in-ring, area-weighted medians). B25119 owner/renter median income. Invariant: ACS county-only fails check-live.

**IRS:** outflow CSV + net_migration_returns / net_migration_agi.

**BPS:** confirmed T36M 456+532+20=1008 *units*; metric description documents units-not-buildings and no disaster-rebuild split.

**HUD IL:** public `Section8-FY26.xlsx` no-token path (median2026, l50_4).

INV-7 baseline 11 files / 149 asserts. Golden tolerances unchanged.

## 2026-08-15 — rings, MTSP max rent, affordability, BPS series, LODES RAC

**Hole:** ACS already wrote tract and 1/3/5-mile rings, but the derived layer loaded only `GeoKeySet.pairs()` (subject county/place/one tract), so the report still read as county-only. BPS hid the 2025 collapse behind a latest-year metric. LODES was a single C000. LIHTC rents were not first-class.

**Corrections:**
- Report prints RING TABLES first, then TRACT TABLE, then COUNTY CONTEXT. `live_gate` fails if any `acs_*` metric omits ring rows.
- `hud_il` parses public `MTSP-IncAvg-Data-FY26.xlsx` (50/60/80% by household size). Derived `lihtc_max_rent_{br}br_{ami}` uses published person limits; Section 42 4-person formula is the cross-check. Golden: Calcasieu 2BR 60% = 1255.5.
- Affordability gap metrics and `supply_pct_renter_stock_t36m` at county, tract, and ring.
- BPS emits `bps_mf_units` for 2023, 2024, and 2025. Golden T36M 1008 unchanged; 2025 = 20.
- LODES WAC CNS sectors plus RAC (jobs held by residents).
- Derived store load includes rings, all county tracts, and nation (US000).

INV-7 baseline 13 files / 196 asserts. Golden tolerances unchanged.

## 2026-08-15 — derived geo invariant, LODES readout, BPS county-only, LIHTC concentration

**Hole:** derived ACS metrics at rings were a store-load bug the suite could not see. `supply_pct_renter_stock_t36m` mixed county BPS with ring renter stock (1-mile printed 272%).

**Corrections:**
- `derived_geo_coverage_failures`: a derived metric must exist at every (geo_type, geo_code) where all of its same-geo inputs exist and the formula is computable (positive denom; rent-burden universe minus not-computed). Wired into `live_gate`. Zero-denom ACS tracts are not a missing-output failure.
- `supply_pct_renter_stock_t36m` is county-only; BPS descriptions say county-only by construction.
- LODES top-8 WAC vs RAC in the text report; derived `emp_sector_hhi_rac` and `inflow_outflow_job_ratio`.
- `lihtc_units` at 1/3/5-mile rings; `lihtc_units_per_100_renter_units` uses the same ring's renter stock.

INV-7 baseline 13 files / 207 asserts. Golden tolerances unchanged.

## 2026-08-15 — Deal Engine v2 (underwrite + screen)

**Hole:** market layer green; no pricing engine; Huntington address on Beglis deal; Excel defects D1–D12; unverified inputs could look like findings.

**Corrections:**
- Re-resolved Beglis; `subject_address` required on ring observations; deal/snapshot address mismatch fails.
- Provenance P1–P5: Peppermill (4 verified fields) is `INDICATIVE_ONLY` and never emits max supportable price.
- Engine derives NOI, line-item OpEx, default exit cap +50bps, three LTVs, monthly lease-up, growth after stabilization, IRR/EM/CoC, five-scenario solver, Monte Carlo, market-informed ESTIMATED defaults.
- FastAPI `/v1/deals` + print HTML `/deals/:id`. React SPA at `/ui`. Playwright against the print page.
- Thresholds in `config/underwrite/thresholds.yaml`.

## 2026-08-15 — Deal Engine v3 loop

**Cause:** v2 could render a full report with zero rings for the subject address; class was treated as data; there was no one-button readout.

**Change:** ring-binding fail-closed; live address 70665; SUBJECTIVE `property_class`; deterministic readout rules + MOE gates; HUD Picture adapter; `/v1/analyses` SSE + CLI `analyze`; `/` analysis page.

**Outcome:** `uv run python scripts/check.py` green: ring binding, readout rules, MOE gates, HUD Picture (mocked; live 404 is BLOCKED_EXTERNAL), orchestration/SSE, Playwright analysis page, Monroe replicate, check-live at Beglis 70665.

## 2026-08-15 — Part 0 severity ranks

**Cause:** one HIGH neighborhood fact (2006 code cycle) read as a verdict; snapshot numbers sat above the documents that actually stop a buy.

**Change:** `CRITICAL | HIGH | MEDIUM | INFO` ranks. `flood_in_sfha` is CRITICAL. Fact rules are INFO. Synthetic CRITICAL findings for missing insurance quote, unknown/recorded LURA, and unverified ask. Verdict holds three findings, CRITICAL-first. Snapshot moved to collapsed appendix. Color encodes severity only.

**Outcome:** unit severity tests pass; Playwright asserts distinct `finding-CRITICAL/HIGH/MEDIUM/INFO` treatments and snapshot `.num` has no `text-red`/`text-amber`.

## 2026-08-15 — Parts 1–7: parcel facts, credentials, risk, basis, pipeline, research, charts

**Cause:** the ask was treated as a verified price; parcel and insurance were “no API”; BEA/USPS stayed stubbed with keys present; NRI was composite-only; QCT/DDA/OZ/SAFMR/LHC were missing; the rent chart was a single series.

**Change:** five-field manual `parcel_facts`/`comp_sales` with 422 on missing provenance; ask is ASSUMED. Real BEA CAINC1 and HUD USPS fetch when keys exist. NRI per-peril from live fields (`HRCN_*`, `SWND_*`, `CFLD_*`, inland `IFLD_*`). OpenFEMA NFIP, `InsuranceQuote`, QCT/DDA/OZ, ZIP-only SAFMR, LHC pipeline. Parcel research doc only — no adapter. Four-line affordability chart, PEP/BPS sparklines, print CSS. HUD FMR/IL fall back to the public workbook when the USER API returns non-200.

**Outcome:** `uv run python scripts/check.py` green, including Playwright parcel provenance, Monroe replicate, and check-live at Beglis 70665.

## 2026-08-16 — Free data sources + rent-comp survey (Tier 1)

**Cause:** Picture zip URLs 404; NFIP `$filter` on 3-digit county returned count=0; NHPD is login-walled; no CHAS/Zillow/storm history; no called rent comps.

**Change:** Picture 2025 xlsx; NFIP 5-digit `countyCode`; ACS vacancy / 5+ / 20+ / year-built shares (labeled ACS, never USPS). HUD MF Section 8 Excel (`.xls` contracts + property xlsx) for 3-mile/tract expirations; CHAS 2018-2022 tract corroboration; ZORI/ZHVI ZIP indexes with no county fallback; OpenFEMA declarations (PA 400 does not zero counts); NOAA Storm Events last 20 years. Manual `comp_surveys` with five-field provenance; occupancy gap > 8 points is HIGH. NHPD skipped.

## 2026-08-16 — Tier 2 workforce / lending / traffic

**Cause:** Tier 1 check-live was green; remaining free files were QWI, HMDA volume, FDIC SOD, USDA 515, LaDOTD AADT, BLS OEWS.

**Change:** Six adapters, registered, not in `completeness.LAYERS`. QWI streams the Louisiana county gzip (API is key-gated). HMDA uses Data Browser aggregations (not the national LAR zip). FDIC SOD filters `STCNTYBR`. USDA 515 xlsx is discovered from the MFH index. AADT is nearest vertex in the 3-mile ring. OEWS uses the BLS public API (HTML table 403s).

**Outcome:** `uv run python scripts/check.py` green (169 unit/integration, live 9 passed in 9:28). New adapters remain registered but not in `completeness.LAYERS`.






