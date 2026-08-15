# Confirmed sources

Corrections to the prompt notes are flagged with **CORRECTION**.

## census_geocoder

- **Endpoint:** `GET https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress`
- **Auth:** none
- **Confirmed params:** `address`, `benchmark=Public_AR_Current`, `vintage=Current_Current`, `format=json`
- **CORRECTION:** default payload does **not** include CBSA, ZCTA, or school district. A second request with `layers=Metropolitan Statistical Areas,2020 Census ZIP Code Tabulation Areas,Unified School Districts` returns them. Specifying only those layers drops tract/place/block.
- **Sulphur sample:** county `22019`, place `2273640`, tract `22019002800`, block `220190028001011`, CBSA `29340`, ZCTA `70663`, school district `2200330`. Coordinates lon/lat = x/y.
- **Cadence:** on demand. **Verdict:** usable. Sample: `tests/fixtures/http/census_geocoder_default.json`

## census_acs

- **Endpoint (with key):** `GET https://api.census.gov/data/{year}/acs/acs5`
- **Auth:** `key=` query param. Signup: https://api.census.gov/data/key_signup.html
- **CORRECTION (2026-08-15):** without a key the API returns HTML "Missing Key" with HTTP 200. Stored path: pipe-delimited summary files on `www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/acsdt5y2023-{table}.dat`. County `GEO_ID=0500000US{fips}`. Columns are `B01003_E001` / `B01003_M001`, not `B01003_001E`.
- **Dual-path:** when `CENSUS_API_KEY` is present, fetch the same variables from the API and diff vs www2. Relative difference over 1% is `FAILED` (logged to `DISCREPANCIES.md`), not a warning.
- **Vintage in code:** 2023 until a live 2024 200 is confirmed.
- **Verdict:** usable without a key via summary files.

## census_pep

- **CORRECTION:** county totals CSV, no key: `https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/counties/totals/co-est2024-alldata.csv` (HTTP 200). Match `STATE`+`COUNTY`. Write each `POPESTIMATEYYYY` year and `ESTIMATESBASE2020` (Calcasieu = 216785).
- **Place 2020 base:** `https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/cities/totals/sub-est2024_{state}.csv`. SUMLEV 162 (incorporated place). Sulphur city PLACE=73640 ESTIMATESBASE2020=21826.
- **Land area:** 2020 Gazetteer place zip `https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_place_national.zip`. GEOID 2273640 ALAND_SQMI=11.219, INTPTLAT=30.229792, INTPTLONG=-93.356343.
- **Verdict:** usable without a Census API key.

## census_bps

- **Endpoint:** `https://www2.census.gov/econ/bps/County/co{year}a.txt` (comma-delimited annual county; not fixed-width).
- **MF units:** 2-unit + 3-4 unit + 5+ unit *units* columns (estimates, not reported-only). Trailing 36 months = sum of the last three annual files (`BPS_ANNUAL_YEARS`).
- **Verdict:** usable. Calcasieu 2025 1-unit 448, 2-unit 20, 5+ 0 (real zero).

## bls_laus

- **Endpoint:** `POST https://api.bls.gov/publicAPI/v2/timeseries/data/` with a JSON body (`seriesid`, `startyear`, `endyear`). Empty/mangled body → `REQUEST_FAILED`.
- **Series:** `LAUCN` + 5-digit county FIPS + `0000000` + 3-digit measure (`003` rate, `004` unemployed, `005` employed, `006` labor force). Calcasieu rate = `LAUCN220190000000003`.
- **Dash months:** skip `value="-"`.
- **Auth:** none required; `BLS_API_KEY` raises the daily cap.
- **Verdict:** usable.

## bls_qcew

- **Endpoint:** `GET https://data.bls.gov/cew/data/api/{year}/{qtr}/area/{fips}.csv`
- **Auth:** none
- **Notes:** prompt example path is correct. Pull `own_code=0` (all ownerships). NAICS `10` = total, `23` = construction.
- **Latest quarter (2026-08-15):** 2025Q4 area file has rows (Calcasieu month3 total 89107). 2026Q1 is HTTP 404.
- **County profile cross-check:** BLS County Employment and Wages Table 1, Q4 2025, Calcasieu 89.1 thousand = 89100. https://www.bls.gov/news.release/cewqtr.t01.htm
- **Verdict:** usable. Year/quarter in `constants.py`.

## usgs_elevation

- **Endpoint:** `GET https://epqs.nationalmap.gov/v1/json?x={lon}&y={lat}&wkid=4326&units=Feet`
- **Auth:** none.
- **Point:** 2020 Gazetteer place centroid for GEOID 2273640 (`INTPTLAT=30.229792`, `INTPTLONG=-93.356343`), not the geocoded seed address.
- **Looked up 2026-08-15:** EPQS value 14.772739468790641 ft at that centroid. Seed-address city hall was ~13.67 ft.
- **Verdict:** usable. Prompt URL is current.

## hud_fmr / hud_il / hud_usps_vacancy / hud_lihtc

- **FMR API:** HUD USER token. **No-token fallback:** public workbook `https://www.huduser.gov/portal/datasets/fmr/fmr2026/FY26_FMRs.xlsx` (HTTP 200, Mozilla UA). Lake Charles HMFA / Calcasieu Parish `fmr_2` = 1217 (FY2026).
- **IL:** HUD USER token **or** public workbook `https://www.huduser.gov/portal/datasets/il/il26/Section8-FY26.xlsx` (HTTP 200). Calcasieu `median2026=93000`, `l50_4=46500`.
- **MTSP / LIHTC limits:** public workbook `https://www.huduser.gov/portal/datasets/mtsp/mtsp26/MTSP-IncAvg-Data-FY26.xlsx` (HTTP 200). Calcasieu / Lake Charles HMFA `lim50_26p4=46500`, `Lim60_26p3=50220`, `Lim60_26p4=55800`, `Lim80_IA_26p3=66960`. 80% AMI is only in the income-averaging file. Parsed by `hud_il` (same host); no new adapter.
- **LIHTC:** `https://www.huduser.gov/portal/datasets/lihtc/LIHTCPUB.zip` — **no token**. Engine UA `deal-engine/0.1` returned HTTP 202 size 0. **Mozilla/5.0 User-Agent → 200, ~21MB.** Zip contains `LIHTCPUB.DBF` (not CSV). 3-mile haversine using `RING_RADIUS_METERS`.
- **USPS vacancy:** separate HUD USER dataset. `BLOCKED_EXTERNAL`. Not filled from ACS.

## fema_nri

- **CORRECTION:** `hazards.fema.gov` NRI county zip **301** to RAPT. OpenFEMA table API 404.
- **Working:** ArcGIS FeatureServer `https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/National_Risk_Index_Counties/FeatureServer/0/query?where=STCOFIPS='22019'&outFields=STCOFIPS,RISK_SCORE,RISK_RATNG,EAL_SCORE&returnGeometry=false&f=json`
- **INV-2:** `source.base_url` host is `services.arcgis.com`.
- Calcasieu live: RISK_SCORE ~95.7, “Relatively High”.

## epa_echo

- **Endpoint:** `GET https://echodata.epa.gov/echo/echo_rest_services.get_facility_info?output=JSON&p_lat=&p_long=&p_radius=3`
- Raw 3-mile count is noisy. Metrics: total (`QueryRows`), major sources (`FacMapIcon` contains `-MJ-`), TRI reporters (`TRIFlag=Y`). Do not use `AIRFlag==Y` as major.

## irs_migration

- **Endpoint:** `https://www.irs.gov/pub/irs-soi/countyinflow2223.csv` (HTTP 200). `2324` is 404.
- Dest county: `y2_statefips`+`y2_countyfips`. Total US+foreign inflow: `y1_statefips=96`, `y1_countyfips=000`. Stream; do not store one obs per origin.

## lehd_lodes

- **WAC:** `https://lehd.ces.census.gov/data/lodes/LODES8/{st}/wac/{st}_wac_S000_JT00_2023.csv.gz`
- **RAC:** `https://lehd.ces.census.gov/data/lodes/LODES8/{st}/rac/{st}_rac_S000_JT00_2023.csv.gz` (HTTP 200).
- Filter `w_geocode[:5]` (WAC) / `h_geocode[:5]` (RAC) `== county_fips` (not `startswith`). Sum `C000` plus CNS01-CNS20 mapped to NAICS sectors. State path from FIPS, not hardcoded to Louisiana.

## planetary_computer

- **CORRECTION:** Planetary Computer STAC catalog (136 collections, 2026-08-15) has **no VIIRS / nighttime-lights / Black Marble collection**. Adapter is `BLOCKED_EXTERNAL` — will not substitute another satellite product. Later path only: NASA Black Marble via LAADS DAAC + Earthdata login. Not built.

## fema_nfhl

- **Endpoint:** `GET https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query`
- **CORRECTION:** Flood Hazard Zones is layer **28** (not guessed). Confirmed via MapServer `f=json` on 2026-08-15.
- **Sulphur sample:** `FLD_ZONE=X`, `ZONE_SUBTY=AREA OF MINIMAL FLOOD HAZARD`, `SFHA_TF=F`.
- **Verdict:** usable.

## epa_echo

- **Endpoint:** `GET https://echodata.epa.gov/echo/echo_rest_services.get_facility_info?output=JSON&p_lat=&p_long=&p_radius=3`
- **Confirmed:** HTTP 200, `Results.QueryRows` plus `Facilities[]`. Sulphur 3-mile ring returned hundreds of rows.
- **Verdict:** usable. Adapter stores counts, not one observation per facility.


