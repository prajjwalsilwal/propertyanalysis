"""Map Census state FIPS to USPS abbreviation for readout bags."""

from __future__ import annotations

from deal_engine.constants import STATE_FIPS_TO_STUSAB


def state_abbr_from_fips(state_fips: str | None) -> str:
    """Return uppercase USPS abbr from 2-digit FIPS. Unknown → XX (never invent LA)."""
    if not state_fips:
        return "XX"
    key = str(state_fips).strip().zfill(2)
    abbr = STATE_FIPS_TO_STUSAB.get(key)
    if not abbr:
        return "XX"
    return abbr.upper()
