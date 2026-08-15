# Blockers

These need a human. Adapters depending on missing credentials are coded, tested with fixtures, and marked `BLOCKED_NEEDS_CREDENTIAL` at runtime until the env var is set.

## Credentials

| Env var | Signup | Adapters |
|---|---|---|
| `CENSUS_API_KEY` | https://api.census.gov/data/key_signup.html | `census_acs`, `census_pep` |
| `HUD_USER_TOKEN` | https://www.huduser.gov/hudapi/public/register | `hud_fmr`, `hud_il` (and USPS vacancy / LIHTC if they share the token) |
| `BEA_API_KEY` | https://apps.bea.gov/api/signup/ | `bea_regional` |
| `BLS_API_KEY` | https://data.bls.gov/registrationEngine/ | optional for `bls_laus` (higher limits) |
| `DATABASE_URL` | local Docker PostGIS via `docker compose up -d`, or any Neon-compatible URL | all writes |

Copy `.env.example` to `.env` and fill keys. No adapter code changes should be required after that.

## Docker

PostGIS tests use `testcontainers` + `postgis/postgis:16-3.4`. Docker Desktop must be running.
