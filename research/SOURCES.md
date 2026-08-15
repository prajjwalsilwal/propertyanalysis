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

- **Endpoint:** `GET https://api.census.gov/data/{year}/acs/acs5`
- **Auth:** `key=` query param. Signup: https://api.census.gov/data/key_signup.html
- **Shape:** JSON array of arrays, first row header. Estimate columns end in `E`, margins in `M`.
- **Vintage in code:** 2023 until a live 2024 200 is confirmed.
- **Verdict:** usable with key.

## census_pep

- **Endpoint starting point:** `GET https://api.census.gov/data/{year}/pep/population?get=NAME,POP&for=county:*&in=state:*`
- **Auth:** Census key. **Verdict:** coded; live year must be confirmed (`PEP_VINTAGE_YEAR`).

## bls_qcew

- **Endpoint:** `GET https://data.bls.gov/cew/data/api/{year}/{qtr}/area/{fips}.csv`
- **Auth:** none
- **Notes:** prompt example path is correct. Pull `own_code=0` (all ownerships). NAICS `10` = total, `23` = construction.
- **Verdict:** usable. Year/quarter in `constants.py`.

## usgs_elevation

- **Endpoint:** `GET https://epqs.nationalmap.gov/v1/json?x={lon}&y={lat}&wkid=4326&units=Feet`
- **Auth:** none. **Verdict:** usable. Prompt URL is current.

## hud_fmr / hud_il / hud_usps_vacancy / hud_lihtc

- **Auth:** HUD USER token. Not yet live-confirmed in this run.
- **Status:** `BLOCKED_NEEDS_CREDENTIAL` until `HUD_USER_TOKEN` is set. Code still to land for USPS vacancy / LIHTC downloads.

## fema_nfhl

- **Endpoint:** `GET https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query`
- **CORRECTION:** Flood Hazard Zones is layer **28** (not guessed). Confirmed via MapServer `f=json` on 2026-08-15.
- **Sulphur sample:** `FLD_ZONE=X`, `ZONE_SUBTY=AREA OF MINIMAL FLOOD HAZARD`, `SFHA_TF=F`.
- **Verdict:** usable.

## epa_echo

- **Endpoint:** `GET https://echodata.epa.gov/echo/echo_rest_services.get_facility_info?output=JSON&p_lat=&p_long=&p_radius=3`
- **Confirmed:** HTTP 200, `Results.QueryRows` plus `Facilities[]`. Sulphur 3-mile ring returned hundreds of rows.
- **Verdict:** usable. Adapter stores counts, not one observation per facility.

## usgs_elevation

- **Confirmed live:** `value` 13.67 feet at Sulphur city hall coordinates. Prompt URL is current.

## planetary_computer

- **CORRECTION:** Planetary Computer STAC catalog (136 collections, 2026-08-15) has **no VIIRS / nighttime-lights / Black Marble collection**. `noaa-cdr-viirs-ndc` and `black-marble` return HTTP 404. Adapter is `BLOCKED` — will not substitute another satellite product.

## hud_usps_vacancy

- Separate HUD dataset page, not the public FMR/IL API. `BLOCKED` pending access. Not filled from ACS vacancy.

