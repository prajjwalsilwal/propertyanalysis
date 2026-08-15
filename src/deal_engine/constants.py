"""Documented numeric constants.

INV-10: adapter modules must not embed numeric literals greater than 1000.
Put those values here with a human-readable reason.
"""

from __future__ import annotations

from datetime import UTC, datetime

# Wall clock for INV-3: no observation may predate the start of this build.
BUILD_EPOCH: datetime = datetime(2026, 8, 15, tzinfo=UTC)

# HTTP retry (adapter contract: max 4 attempts, exponential backoff, honor Retry-After)
MAX_RETRY_ATTEMPTS: int = 4
INITIAL_BACKOFF_SECONDS: float = 0.5
BACKOFF_MULTIPLIER: float = 2.0
HTTP_TIMEOUT_SECONDS: float = 60.0

# 3-mile ring used for LIHTC proximity and EPA ECHO facility search.
# 3 * 1609.344 m/mile = 4828.032 m
RING_RADIUS_MILES: int = 3
RING_RADIUS_METERS: float = 4828.032
METERS_PER_MILE: float = 1609.344

# ACS 5-year vintage used for census_acs. Confirmed against api.census.gov; bump when a newer year 200s.
ACS_VINTAGE_YEAR: int = 2023

# QCEW year/quarter used for bls_qcew. Confirmed against data.bls.gov area CSV.
QCEW_YEAR: int = 2024
QCEW_QUARTER: int = 4

# Census PEP vintage year. Confirmed against api.census.gov/data/{year}/pep/population.
PEP_VINTAGE_YEAR: int = 2023

# Planetary Computer v0: VIIRS nighttime lights monthly mean, 2015 through present.
VIIRS_START_YEAR: int = 2015

# Census Geocoder extra layers that are omitted from the default geography payload.
GEOCODER_EXTRA_LAYERS: str = (
    "Metropolitan Statistical Areas,"
    "2020 Census ZIP Code Tabulation Areas,"
    "Unified School Districts"
)

# FEMA NFHL MapServer layer id for Flood Hazard Zones, confirmed 2026-08-15 against
# https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer?f=json
NFHL_FLOOD_ZONE_LAYER: int = 28
