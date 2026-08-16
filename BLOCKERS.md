# Blockers

These need a human. Adapters depending on missing credentials or a dataset that does not exist are marked `BLOCKED_EXTERNAL`. `UNFINISHED` is not a valid stopping state.

## Credentials

| Env var | Signup | Adapters |
|---|---|---|
| `CENSUS_API_KEY` | https://api.census.gov/data/key_signup.html | optional: `census_acs` uses the API when set; otherwise www2 summary files |
| `HUD_USER_TOKEN` | https://www.huduser.gov/hudapi/public/register | optional for `hud_fmr` / `hud_il` (public FY workbooks are the no-token path); still required for other HUD USER datasets |
| `BEA_API_KEY` | https://apps.bea.gov/api/signup/ | `bea_regional` |
| `BLS_API_KEY` | https://data.bls.gov/registrationEngine/ | optional for `bls_laus` (higher limits) |
| `DATABASE_URL` | local Docker PostGIS via `docker compose up -d`, or any Neon-compatible URL | all writes |

Copy `.env.example` to `.env` and fill keys. LIHTC, BPS, NRI, LODES, IRS, LAUS, QCEW, NFHL, ECHO, USGS, PEP, ACS (summary files), FMR (FY workbook), IL (Section8 FY workbook), and MTSP (income-averaging workbook) do not need keys.

## External / not in this engine

| Item | Status | Why |
|---|---|---|
| `planetary_computer` / VIIRS | `BLOCKED_EXTERNAL` | Planetary Computer STAC has no nighttime-lights collection. Do not substitute. Later: NASA Black Marble via LAADS DAAC + Earthdata login. Lowest value; not built. |
| `hud_usps_vacancy` | `BLOCKED_EXTERNAL` when `HUD_USER_TOKEN` is missing or the USPS dataset returns non-200. Not estimated from ACS. Signup: https://www.huduser.gov/hudapi/public/register |
| `bea_regional` | `BLOCKED_EXTERNAL` when `BEA_API_KEY` is missing. Real CAINC1 fetch when the key is set. Signup: https://apps.bea.gov/api/signup/ |
| `hud_picture_subsidized` | usable via 2025 xlsx | `TRACT_AKMN_2024.zip` 404s; current files are `TRACT_AK_MN_2025_2020census.xlsx` / `COUNTY_2025_2020census.xlsx`. |
| `nhpd` | skipped | preservationdatabase.org login wall; no public API. Do not scrape. Expiration inventory is HUD MF Section 8 Excel. |
| Zillow missing ZIP | `BLOCKED_EXTERNAL` | ZIP not on the Research publication list. Never copy county/ACS/FMR into the ZIP cell. |

## Docker

PostGIS tests use `testcontainers` + `postgis/postgis:16-3.4`. Docker Desktop must be running. `check-live` uses the same database fixture and real HTTP.
