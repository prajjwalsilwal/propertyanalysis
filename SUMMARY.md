# SUMMARY

Acceptance suite (`uv run python scripts/check.py`, equivalent to `make check`) is green: ruff, mypy --strict, unit/integration, invariants INV-1–10, Sulphur e2e, Monroe replicate with zero Python changes.

## What works

- **Geo resolver** — Census Geocoder, two-request merge (default geographies + explicit CBSA/ZCTA/school-district layers). Sulphur live check: county `22019`, place `2273640`, CBSA `29340`.
- **Observation store** — PostgreSQL/PostGIS schemas `market` and `deal`. SQLAlchemy Core upserts on the natural key. `retrieval_url` and `retrieved_at` are required.
- **Adapters that parse real payloads (fixture-tested, live-confirmed where noted):**
  - `census_geocoder` — writes lat/lon with the geocoder URL
  - `census_acs` — estimates + MOE (needs `CENSUS_API_KEY`)
  - `census_pep` — county POP (needs key)
  - `bls_qcew` — area CSV, NAICS 10 and 23 plus by-industry rows (no key)
  - `usgs_elevation` — 3DEP point elevation (Sulphur live: 13.67 ft)
  - `fema_nfhl` — layer 28 Flood Hazard Zones (Sulphur live: zone X, SFHA F)
  - `epa_echo` — 3-mile facility count + SNC count (Sulphur live: HTTP 200, hundreds of facilities)
- **Derived features** — `renter_share`, rent-burden ratios, construction share / permanent base, population CAGRs when inputs exist. Missing inputs are logged, never written as zero.
- **API + CLI** — resolve, ingest, profile, series, completeness, properties; `deal-engine ingest|report|doctor`.
- **Replicate** — `config/markets/monroe_la.yaml` (Ouachita `22073`, CBSA `33740`) ingest/report with the same code.

## BLOCKED and why

| Item | Status | Why |
|---|---|---|
| `CENSUS_API_KEY` | `BLOCKED_NEEDS_CREDENTIAL` | Free key: https://api.census.gov/data/key_signup.html |
| `HUD_USER_TOKEN` | `BLOCKED_NEEDS_CREDENTIAL` | Free token: https://www.huduser.gov/hudapi/public/register |
| `BEA_API_KEY` | `BLOCKED_NEEDS_CREDENTIAL` | Free key: https://apps.bea.gov/api/signup/ |
| `census_bps` | `BLOCKED` | County file probe exists; fixed-width parser not confirmed |
| `bls_laus` | `BLOCKED` | Will not guess LAUS series IDs |
| `hud_usps_vacancy` | `BLOCKED` | Separate HUD access; not filled from ACS |
| `hud_lihtc` | `BLOCKED` | Download + 3-mile join not wired |
| `fema_nri` | `BLOCKED` | County CSV zip URL not confirmed |
| `lehd_lodes` | `BLOCKED` | Large files; streaming county filter not wired |
| `irs_migration` | `BLOCKED` | Latest SOI CSV URL not confirmed |
| `planetary_computer` | `BLOCKED` | STAC catalog 2026-08-15 has **no VIIRS/nighttime-lights collection** (404 on `black-marble` / `noaa-cdr-viirs-ndc`). Not substituting another dataset. |

Copy `.env.example` to `.env`. Adapters that need keys are already written; they should run without code changes once the vars are set.

## Sulphur completeness by layer

This is the **honest suite score** (empty PostGIS, geocoder mocked, no credentials, unmocked HTTP → 404). Live completeness will rise when keys are present and file parsers land — it will not be backfilled with estimates.

| Layer | Declared metrics | Populated in suite e2e | Fraction |
|---|---|---|---|
| geo | 2 (`geocoder_lat`, `geocoder_lon`) | 2 | 1.00 |
| census | 14 (ACS+PEP+BPS) | 0 | 0.00 |
| labor | 5 (QCEW+LAUS+BEA) | 0 | 0.00 |
| hud | 9 | 0 | 0.00 |
| risk | 6 (NFHL+NRI+ECHO+USGS) | 0 | 0.00 |
| flows | 2 | 0 | 0.00 |
| satellite | 1 | 0 | 0.00 |
| derived | 13 | 0 | 0.00 |
| **overall** | **52** | **2** | **0.038** |

Unregistered adapters count as gaps (a `__missing_adapter__*` slot), so omitting code cannot inflate the score.

## Three things to build next

1. **BPS trailing-36-month multifamily permits** — unlocks `supply_demand_ratio` with household growth.
2. **HUD FMR/IL + LIHTC points** once `HUD_USER_TOKEN` is in `.env` — rent ceilings and `lihtc_units_within_3mi`.
3. **QCEW national pull + 2-digit HHI/LQ** and LODES streaming filter — labor concentration and workplace flows without loading whole state files.
