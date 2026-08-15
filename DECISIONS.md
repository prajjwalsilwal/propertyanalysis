# Decisions

Format: choice, rejected alternative, reason.

## Default suite never calls live government APIs

**Choice:** pytest uses `respx` fixtures. e2e/replicate mock the Census Geocoder (and any registered adapter URLs) against saved payloads. `deal-engine doctor` is the live smoke path.

**Rejected:** live e2e ingest against Census/BLS/HUD.

**Why:** the spec forbids live calls in the default suite, and unattended live APIs would make `make check` flaky.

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
