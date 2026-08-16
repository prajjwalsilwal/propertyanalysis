# Decisions

Format: choice, rejected alternative, reason.

## Default suite mocks HTTP; check-live does not

**Choice:** unit/e2e/replicate use `respx` fixtures. `make check-live` (and `make check`) runs a live Sulphur ingest with real HTTP and fails if overall completeness < 0.60, any non-satellite layer is 0.00, or any adapter reports SUCCESS with zero rows.

**Rejected:** treating a mocked ingest of two geocoder points on an otherwise empty store as a green suite.

**Why:** a green suite on an empty database is a false pass.

## BLOCKED split into BLOCKED_EXTERNAL vs UNFINISHED

**Choice:** `BLOCKED_EXTERNAL` = credential missing, endpoint gone, or dataset does not exist. `UNFINISHED` = the agent did not complete the parser. `UNFINISHED` is not a valid stopping state for a specified adapter.

**Rejected:** a single `BLOCKED` status covering both "I stopped" and "the source is gone."

**Why:** the five file adapters were unfinished, not externally blocked. Planetary Computer VIIRS remains `BLOCKED_EXTERNAL`.

## Geo resolver uses two Census Geocoder requests

**Choice:** one default `onelineaddress` call plus one call with explicit `layers` for CBSA, ZCTA, and unified school districts, then merge.

**Rejected:** a single `layers=all` request; stuffing CBSA only in market YAML.

**Why:** a live Sulphur request showed the default payload omits CBSA/ZCTA/school district. Specifying only the extra layers drops tract/place/block. Two requests preserve both. Market YAML still names the market's county/CBSA for ingest targeting; the geocoder is the source of the subject point.

## Derived features use source `derived` with host `deal-engine.invalid`

**Choice:** derived observations are written with `source.code=derived`, `base_url=https://deal-engine.invalid/features`, `retrieval_url=https://deal-engine.invalid/features/{metric}`.

**Rejected:** copying an input government URL onto the derived row; writing zeros when inputs are missing.

**Why:** INV-2 requires the retrieval host to match a registered source. Attributing a computed ratio to Census would be a lie. Missing inputs skip the metric (spec).

## SQLAlchemy Core only for observations

**Choice:** `sqlalchemy.Table` + insert/on_conflict. Schema applied via `SCHEMA_SQL` (Alembic upgrade runs the same SQL).

**Rejected:** ORM mapped classes.

**Why:** spec: analytics store, not CRUD.

## Monroe is config-only

**Choice:** `config/markets/monroe_la.yaml` is the replicate target. No Python branch on market id.

**Rejected:** hardcoding Calcasieu FIPS anywhere in adapters.

**Why:** the replicate acceptance test.

## Windows async Postgres

**Choice:** `WindowsSelectorEventLoopPolicy` in pytest on win32 and in `db/engine.py`.

**Rejected:** switching the writer to sync psycopg.

**Why:** psycopg async refuses ProactorEventLoop. Selector loop is the documented workaround; production on Linux/Neon is unaffected.

## Completeness treats undeclared adapter slots as zero populated, not as success

**Choice:** each layer lists expected adapter codes. Missing adapters count as declared-empty until registered. Overall fraction is populated_metrics / declared_metrics.

**Rejected:** omitting a layer until the adapter exists (would inflate completeness).

**Why:** honest scoreboard.

## Completeness never certifies production-ready

**Choice:** if `CENSUS_API_KEY`, `HUD_USER_TOKEN`, or `BEA_API_KEY` is absent, the ingest writes `adapter_run.adapter=credentials` with status `DEGRADED` and the report JSON `run_status` is `DEGRADED` (unless an adapter `FAILED`). Completeness fraction is unchanged.

**Rejected:** treating a high completeness score as production-ready when official APIs were not authorized.

**Why:** www2/xlsx fallbacks keep the store populated; they do not replace keyed APIs.

## ACS dual-path: store www2, fail on API disagreement

**Choice:** always persist ACS summary-file (www2) observations. When `CENSUS_API_KEY` is present, fetch the same variables from the Census API and diff. Relative difference over 1% is adapter `FAILED` and is logged to `DISCREPANCIES.md`. Agreement keeps www2 as the no-key fallback.

**Rejected:** storing the API path when a key is present and treating www2 as unused; treating mismatches as warnings.

**Why:** the summary-file parser is the no-key path. Disagreement means the parser is wrong.

## Golden values are the correctness tests

**Choice:** `tests/live/test_golden_values.py` asserts independently published figures (PEP estimates base, gazetteer land area, HUD FY FMR 2BR exact, QCEW vs BLS county profile, USGS EPQS at the gazetteer centroid). Tolerance is 2% for counts, exact for FMR.

**Rejected:** treating provenance (INV-1/2) as proof the number is correct; widening tolerance when a parser is off.

**Why:** provenance proves traceability. Only a cited published value proves correctness.

## QCEW private industry detail + US LQ denominators

**Choice:** keep `qcew_emp_total` as own_code=0 NAICS 10 (all-ownership covered employment). Pull own_code=5 for construction, 2-digit supersectors, and private total; pull `US000` for LQ denominators.

**Rejected:** treating the own_code=0 county file as industry-complete (it only carries NAICS 10).

**Why:** county own_code=0 rollups omit industry rows; private ownership carries 2-digit detail.

## ACS tract + rings, never county-only

**Choice:** every ACS metric is written at county, every county tract present in the summary file, and 1/3/5-mile rings around the subject. Ring membership is centroid-in-ring; medians are area-weighted among included tracts. `live_gate` fails if any `acs_*` metric lacks tract rows or ring-level rows (1/3/5-mile). The text report prints RING TABLES first; county is context.

**Rejected:** county-only ACS as a stopping state; full polygon intersection without a GIS dependency.

**Why:** county rent burden is not the submarket. Centroid + area weights are the no-new-deps approximation of area-weighted apportionment.

## HUD IL public workbook

**Choice:** `https://www.huduser.gov/portal/datasets/il/il26/Section8-FY26.xlsx` as the no-token path for `hud_il` (median + l50_4), same pattern as FY26_FMRs.xlsx.

**Rejected:** leaving `hud_il` blocked when a public workbook exists.

**Why:** confirmed HTTP 200 on 2026-08-15.

## LIHTC max rent from published MTSP, not Section 8 alone

**Choice:** parse `https://www.huduser.gov/portal/datasets/mtsp/mtsp26/MTSP-IncAvg-Data-FY26.xlsx` in `hud_il` (same huduser.gov host). Store 50/60/80% limits for 1-8 persons. Derived `lihtc_max_rent_{br}br_{ami}` uses published person limits (1.5 persons/BR, interpolate half-steps, 0.30 x IL / 12). Section 42 size-adjustment from the 4-person limit is a cross-check. 80% exists only in the income-averaging workbook; 50/60 match `MTSP-Data-FY26.xlsx` for Calcasieu.

**Rejected:** deriving LIHTC rents from Section 8 `l50_4` alone (hold-harmless can diverge); a new adapter.

**Why:** HUD publishes MTSP tables separately from Section 8. Lake Charles HMFA 2BR 60% = 0.30 x 50220 / 12 = 1255.5, and 0.90 x Lim60 4-person 55800 = 50220.

## Derived metrics follow their inputs' geography

**Choice:** `live_gate` requires every derived metric in `DERIVED_SAME_GEO_INPUTS` at each (geo_type, geo_code) where all listed inputs have values. `supply_pct_renter_stock_t36m` lists both BPS T36M and ACS renter stock, so it is required only at county. Tract/ring rows are not written.

**Rejected:** silently dividing county permits by ring renter stock; apportioning county permits by ring share of renter stock (that identity-equals the county ratio).

**Why:** a 272% 1-mile "supply" figure is a mixed-geography artifact, not a submarket signal.

## Subject address is Beglis, not Huntington

**Choice:** seed and ingest `2877 S Beglis Pkwy, Sulphur, LA 70663`. Ring observations require `subject_address`. A deal whose snapshot address differs raises `AddressMismatchError`.

**Rejected:** leaving Huntington ring metrics attached to Peppermill.

**Why:** the previous ingest described the wrong location with full confidence.

## Carlyss CDP vs Sulphur city for PEP/USGS

**Choice:** the subject `geo.place` is Carlyss CDP (`2212840`). YAML `place_geoid: "2273640"` is `GeoKeySet.market_place` so PEP city estimates and USGS elevation stay on the Sulphur city centroid.

**Rejected:** forcing Incorporated Place Sulphur onto a point outside the city; moving USGS to the Carlyss centroid (breaks the golden elevation).

**Why:** Census has no Incorporated Place on Beglis. Lying about the place code is worse than overlaying the market's city series.

## Hard loan failures are collected, not thrown

**Choice:** D4 LTP/agency/bridge violations land on `UnderwriteResult.failures` so the deal page still loads.

**Rejected:** raising `UnderwriteBlocked` and 500ing the Peppermill screen.

**Why:** Peppermill must display INDICATIVE_ONLY plus every gate and conflict on one page.

## Print page is server-rendered; React is `/ui`

**Choice:** FastAPI HTML at `/deals/:id` is the meeting one-pager (P4 print stamp, Playwright). React+Vite+TanStack Query+recharts lives at `/ui` and consumes `/v1` JSON.

**Rejected:** making Playwright depend on a Vite build; putting the print stylesheet only in the SPA.

**Why:** a PDF that leaves the building cannot depend on `npm run build`.

## Playwright on Windows uses Proactor, then restores Selector

**Choice:** the Playwright test temporarily sets `WindowsProactorEventLoopPolicy` so the driver can spawn Chromium, then restores the previous policy.

**Rejected:** leaving Proactor set for the rest of the pytest session (breaks async psycopg).

**Why:** `db.engine` selects Selector for Postgres; Playwright subprocess needs Proactor.

## v3: rings bind to subject_address or the report does not render

**Choice:** `require_subject_rings` raises `RingDataMissingError` before a report is returned. Ring cells resolve only from rows whose `subject_address` matches. `check-live` fails if 1/3/5-mile rings for the deal address are absent.

**Rejected:** degrading to county/tract; mixing Huntington rings into a Beglis report.

**Why:** a green suite on the wrong parcel is how the last report lied.

## v3: zip 70665, property_class is SUBJECTIVE, narrative is rules

**Choice:** canonical Beglis address is `2877 S Beglis Pkwy, Sulphur, LA 70665` (Census matched ZIP). `property_class` is SUBJECTIVE and cannot be VERIFIED or enter the scorecard. Readout is `readout/rules.py` only. HUD Picture is a free zip adapter; 404 is BLOCKED_EXTERNAL. One adapter failure degrades section 9; missing subject rings fail the analysis.

**Rejected:** LLM narrative; filling rings from tract; treating broker class as data; killing the run on BEA.

**Why:** the product is a report a stranger can act on, not a confident-looking spreadsheet.

## Severity ranks on the verdict; snapshot is appendix

**Choice:** `Rule.severity` is `CRITICAL | HIGH | MEDIUM | INFO`. Verdict shows the three highest-severity findings. Remaining items group under worth-checking by severity. Snapshot grid is a collapsed appendix. Metric cells are never colored by magnitude.

**Rejected:** coloring a high rent-burden percentage red; treating 2006 code-cycle as a verdict; leaving snapshot as the lead.

**Why:** insurance, LURA, and an unverified ask stop the deal. A neighborhood statistic does not.

## Ask is ASSUMED until LOI/PSA

**Choice:** analysis `asking_price` and Peppermill `purchase_price` are ASSUMED. VERIFIED requires `source_name` containing LOI or PSA plus `source_url`, `retrieved_date`, and `entered_by`. UI copy: “An asking price is not a verified purchase price.”

**Rejected:** treating the seller ask as a verified purchase price.

**Why:** an asking price is a seller assertion.

## SFHA, unknown LURA, and absent insurance quote are CRITICAL

**Choice:** `flood_in_sfha` is CRITICAL. Missing `lura_recorded` is a CRITICAL gap; true + document is CRITICAL; false + provenance clears it. Absent `insurance_quote` is a first-class CRITICAL finding on the verdict, not a section-9 line. This product assumes federally backed or agency-path debt unless the user says otherwise.

**Rejected:** INFO for unknown LURA; burying insurance under “go get these three.”

**Why:** mandatory flood insurance and a recorded rent restriction change whether the deal exists.

## SAFMR is ZIP-only; no county FMR fallback

**Choice:** `hud_safmr_2br` is a ZIP metric. County `hud_fmr_2br` stays labeled county FMR. If Lake Charles is not on HUD’s SAFMR list, adapter status is `BLOCKED_EXTERNAL` with that reason.

**Rejected:** copying county FMR into the SAFMR cell.

**Why:** a silent fallback would look like a Small Area FMR that was never published.

## NRI missing peril is BLOCKED_EXTERNAL, not zero

**Choice:** hurricane / strong wind / coastal flood / riverine flood index + EAL are mapped from the live NRI county FeatureServer: `HRCN_*`, `SWND_*`, `CFLD_*`, and inland flood `IFLD_*` (there is no `RFLD_*` field). An absent field is skipped for that peril (not emitted as 0). An ArcGIS `error` object in a 200 body is `BLOCKED_EXTERNAL`, not FAILED.

**Rejected:** emitting 0 when the FeatureServer omits a column.

**Why:** zero would look like no hazard.

## BEA and HUD USPS fetch when keys exist

**Choice:** `bea_regional` fetches CAINC1 county personal income when `BEA_API_KEY` is set. `hud_usps_vacancy` fetches the HUD USER USPS dataset when `HUD_USER_TOKEN` is set. Missing keys or a non-200 stay `BLOCKED_EXTERNAL`. USPS is never filled from ACS.

**Rejected:** documenting the signup URL and leaving `fetch` as a stub once the key is present.

**Why:** Part 2 is an unblock, not a documentation pass.

## HUD FMR/IL workbook fallback when the USER API returns non-200

**Choice:** a present `HUD_USER_TOKEN` does not disable the public FY workbooks. API 400/401 on the smoke probe or county fetch falls through to the xlsx path. Golden FMR and MTSP values come from those workbooks.

**Rejected:** treating a USER API 400 as a hard block while the FY workbook is reachable.

**Why:** the token is for USPS and other USER datasets; FMR/IL already have a no-token publication.

## No NHPD scrape

**Choice:** skip National Housing Preservation Database. `units_expiring_within_5yr` comes from HUD Multifamily / Section 8 contract expiration dates inside the 3-mile ring (lat/lon or geocoded LA/Calcasieu rows only). Missing coords skip the row; they are not written as zero.

**Rejected:** logging into preservationdatabase.org or inventing LIHTC 15-year expirations from allocation year.

**Why:** NHPD has no public API.

## ZORI/ZHVI are ZIP indexes

**Choice:** metric names `zori_index` and `zhvi_index` at `geo_type=zcta`. UI copy says they are indexes, not a rent roll or a sale. Missing ZIP is `BLOCKED_EXTERNAL`.

**Rejected:** copying ACS, FMR, or county ZHVI into a missing ZIP cell.

**Why:** a silent fallback would look like a Zillow ZIP series that was never published.

## Comp rents are called, not scraped

**Choice:** rent comps exist only via the manual survey panel with five-field provenance. `subject_rent_vs_comp_median` is skipped unless the analysis has an in-place 2BR rent. Occupancy rule is HIGH when survey median exceeds subject occupancy by more than 8 points (subject default 78% ASSUMED). Expiring-subsidy rule is HIGH when 3-mile `units_expiring_within_5yr` > 0 and any of those contracts expire within `hold_years` (default 5).

**Rejected:** scraping listing sites; substituting ACS rent for the subject; treating occupancy gap as a market no.

**Why:** competitor rents are not a public bulk file, and occupancy gap is the value-add thesis.

## Storm HIGH thresholds are documented counts, not US medians

**Choice:** `fema_disaster_count_high` fires at ≥ 10 OpenFEMA declarations for the county. `noaa_storm_damage_high` fires at ≥ $10,000,000 NOAA Storm Events property damage over the last 20 years.

**Rejected:** comparing to a US median without a national series in the store.

**Why:** a relative rank would be invented.

## HUD MF geocode cap

**Choice:** after filtering to Louisiana + county 019, geocode at most 40 rows that lack lat/lon, preferring the subject ZIP/city. Remaining rows without coords are skipped, not written as zero.

**Rejected:** geocoding every Calcasieu HUD MF property on a live ingest.

**Why:** the property extract has no coordinates; unbounded Census Geocoder calls made `check-live` hang.

## HUD MF national Excel is filtered while parsing

**Choice:** `parse_xlsx_table` uses `ElementTree.iterparse` and an optional `keep` callback. HUD MF materializes only Louisiana + county 019 property rows, then contract rows whose `property_id` is in that set. CHAS writes the 226 MB tract zip to a tempfile and scans Table 8 for the subject tract.

**Rejected:** building the full national worksheet tree in memory (`fromstring` of `activeportfoliopropdata.xlsx`).

**Why:** the unfiltered parse held ~5.8 GB and never finished `check-live`.

## Tier 2 uses public extracts, not national dumps

**Choice:** QWI is the LEHD `latest_release` county gzip (streamed); HMDA is Data Browser `actions_taken=1` aggregations; FDIC SOD is `STCNTYBR` + year; USDA 515 is the active-projects xlsx from the MFH index; AADT is the nearest LaDOTD vertex in the 3-mile ring; OEWS is the BLS public API series `OEUM` + 7-digit CBSA.

**Rejected:** Census QWI API without a key (HTML Missing Key / 200); national HMDA LAR zip; FDIC filter by county name; scraping `bls.gov/oes/current` HTML (403); treating `RouteID LIKE '%BEGLIS%'` as the AADT join.

**Why:** those paths 404, 403, return count=0, or are multi-gigabyte files.


