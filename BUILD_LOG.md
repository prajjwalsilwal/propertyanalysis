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

