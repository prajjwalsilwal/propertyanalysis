"""Human labels for analysis stages."""

from __future__ import annotations

ADAPTER_LABELS: dict[str, str] = {
    "census_geocoder": "Locating the property",
    "census_acs": "Pulling census data",
    "census_pep": "Pulling population estimates",
    "census_bps": "Pulling building permits",
    "bls_qcew": "Pulling employment data",
    "bls_laus": "Pulling unemployment data",
    "bea_regional": "Pulling income data",
    "hud_fmr": "Pulling fair market rents",
    "hud_il": "Pulling income limits",
    "hud_usps_vacancy": "Checking USPS vacancy",
    "hud_lihtc": "Pulling tax-credit inventory",
    "hud_picture_subsidized": "Pulling subsidized housing picture",
    "fema_nfhl": "Checking flood maps",
    "fema_nri": "Pulling hazard ratings",
    "epa_echo": "Checking EPA facilities",
    "usgs_elevation": "Pulling elevation",
    "lehd_lodes": "Pulling job locations",
    "irs_migration": "Pulling migration flows",
    "planetary_computer": "Checking satellite catalog",
}


def adapter_label(code: str) -> str:
    return ADAPTER_LABELS.get(code, f"Pulling {code}")
