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
    "hud_mf_section8": "Pulling HUD multifamily contracts",
    "hud_chas": "Pulling CHAS cost-burden tables",
    "zillow_research": "Pulling Zillow ZIP indexes",
    "fema_nfhl": "Checking flood maps",
    "fema_nri": "Pulling hazard ratings",
    "fema_nfip": "Pulling flood insurance claims",
    "fema_disasters": "Pulling FEMA disaster declarations",
    "noaa_storm_events": "Pulling NOAA storm history",
    "hud_qct": "Checking qualified census tracts",
    "hud_dda": "Checking difficult development areas",
    "treasury_oz": "Checking opportunity zones",
    "hud_safmr": "Pulling small-area fair market rents",
    "lhc_pipeline": "Checking the tax-credit pipeline",
    "epa_echo": "Checking EPA facilities",
    "usgs_elevation": "Pulling elevation",
    "lehd_lodes": "Pulling job locations",
    "lehd_qwi": "Pulling quarterly workforce indicators",
    "hmda": "Pulling mortgage originations",
    "fdic_sod": "Pulling branch deposits",
    "usda_rd_515": "Pulling USDA 515 properties",
    "ladotd_aadt": "Pulling traffic counts",
    "bls_oes": "Pulling occupational wages",
    "irs_migration": "Pulling migration flows",
    "planetary_computer": "Checking satellite catalog",
}


def adapter_label(code: str) -> str:
    return ADAPTER_LABELS.get(code, f"Pulling {code}")
