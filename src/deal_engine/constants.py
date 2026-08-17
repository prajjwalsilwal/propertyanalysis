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
# LIHTC zip ~21 MiB and ACS summary tables ~46 MiB need a long read timeout.
HTTP_TIMEOUT_SECONDS: float = 180.0

# 1 / 3 / 5 mile rings for ACS tract aggregation around the subject point.
# 3-mile ring also used for LIHTC proximity and EPA ECHO facility search.
RING_MILES: tuple[int, ...] = (1, 3, 5)
RING_RADIUS_MILES: int = 3
RING_RADIUS_METERS: float = 4828.032
# Below this summed ACS population, ring metrics are null — never copy parish/tract.
RING_MIN_POPULATION: int = 500
METERS_PER_MILE: float = 1609.344
# Mean Earth radius for haversine joins on rings.
EARTH_RADIUS_METERS: float = 6371000.0

# ACS 5-year vintage used for census_acs. Confirmed against api.census.gov; bump when a newer year 200s.
ACS_VINTAGE_YEAR: int = 2023

# QCEW year/quarter used for bls_qcew. Confirmed against data.bls.gov area CSV.
# 2025Q4 is the latest quarter with area-file rows as of 2026-08-15 (2026Q1 is 404).
QCEW_YEAR: int = 2025
QCEW_QUARTER: int = 4
# own_code=0 is all-ownership total (NAICS 10 only on county files). Industry detail
# and construction live under own_code=5 (private). US rollup area_fips is US000.
QCEW_OWN_ALL: str = "0"
QCEW_OWN_PRIVATE: str = "5"
QCEW_US_AREA_FIPS: str = "US000"
# County private 2-digit NAICS aggregation level (confirmed on 2025Q4 area CSV).
QCEW_AGGLVL_COUNTY_2DIGIT: str = "74"
# Nation private 2-digit NAICS aggregation level (US000 own_code=5 industry 23).
QCEW_AGGLVL_US_2DIGIT: str = "14"

# Census 2020 estimates base / gazetteer vintage year. Column ESTIMATESBASE2020.
PEP_CENSUS_BASE_YEAR: int = 2020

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

# BPS annual county files used for the annual MF unit series and trailing-36-month sum.
# Confirmed live as co{year}a.txt on www2.census.gov/econ/bps/County/ (2026-08-15).
BPS_ANNUAL_YEARS: tuple[int, int, int] = (2023, 2024, 2025)

# LAUS public API year window. Series values of "-" (lapse months) are skipped.
LAUS_START_YEAR: int = 2024
LAUS_END_YEAR: int = 2026

# IRS SOI county-to-county inflow file suffix. countyinflow2324.csv was HTTP 404;
# countyinflow2223.csv was HTTP 200 on 2026-08-15.
IRS_SOI_FILE_TAG: str = "2223"
IRS_INFLOW_PERIOD_START_YEAR: int = 2022
IRS_INFLOW_PERIOD_END_YEAR: int = 2023

# LODES8 WAC vintage. Confirmed la_wac_S000_JT00_2023.csv.gz on 2026-08-15.
# RAC is the same vintage: la_rac_S000_JT00_2023.csv.gz (HTTP 200).
LODES_VINTAGE_YEAR: int = 2023
# LODES8 CNS01-CNS20 to NAICS sector codes used as observation value_text.
LODES_CNS_TO_NAICS: tuple[tuple[str, str], ...] = (
    ("CNS01", "11"),
    ("CNS02", "21"),
    ("CNS03", "22"),
    ("CNS04", "23"),
    ("CNS05", "31-33"),
    ("CNS06", "42"),
    ("CNS07", "44-45"),
    ("CNS08", "48-49"),
    ("CNS09", "51"),
    ("CNS10", "52"),
    ("CNS11", "53"),
    ("CNS12", "54"),
    ("CNS13", "55"),
    ("CNS14", "56"),
    ("CNS15", "61"),
    ("CNS16", "62"),
    ("CNS17", "71"),
    ("CNS18", "72"),
    ("CNS19", "81"),
    ("CNS20", "92"),
)
NAICS_SECTOR_LABELS: dict[str, str] = {
    "11": "Agriculture / forestry / fishing",
    "21": "Mining / oil and gas",
    "22": "Utilities",
    "23": "Construction",
    "31-33": "Manufacturing",
    "42": "Wholesale trade",
    "44-45": "Retail trade",
    "48-49": "Transportation / warehousing",
    "51": "Information",
    "52": "Finance / insurance",
    "53": "Real estate / rental",
    "54": "Professional / scientific",
    "55": "Management of companies",
    "56": "Admin / support / waste",
    "61": "Educational services",
    "62": "Health care / social assistance",
    "71": "Arts / entertainment",
    "72": "Accommodation / food services",
    "81": "Other services",
    "92": "Public administration",
}
LODES_TOP_SECTORS: int = 8
PER_HUNDRED: int = 100

# PEP county totals CSV on www2 (no API key). Confirmed HTTP 200 on 2026-08-15.
PEP_COUNTY_CSV_URL: str = (
    "https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/"
    "counties/totals/co-est2024-alldata.csv"
)

# PEP subcounty (place) totals. `{state}` is 2-digit state FIPS. Confirmed
# sub-est2024_22.csv HTTP 200 on 2026-08-15.
PEP_PLACE_CSV_URL_TEMPLATE: str = (
    "https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/"
    "cities/totals/sub-est2024_{state}.csv"
)

# 2020 Census place gazetteer (land area + internal point). www2, no key.
GAZETTEER_PLACE_ZIP_URL: str = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2020_Gazetteer/2020_Gaz_place_national.zip"
)
# 2020 Census tract gazetteer (centroid + land area for ring weights).
GAZETTEER_TRACT_ZIP_URL: str = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2020_Gazetteer/2020_Gaz_tracts_national.zip"
)

# Connectivity-only smoke entity for HUD USER / ACS / BLS / NRI. Washington DC
# county FIPS 11001 as a 10-digit HUD entity. Never used as a subject fetch.
API_SMOKE_COUNTY_FIPS: str = "11001"
HUD_API_SMOKE_ENTITY: str = "1100199999"

# HUD publishes a public FY FMR workbook on huduser.gov (no HUD USER token).
# Confirmed HTTP 200 on 2026-08-15 with a Mozilla User-Agent.
HUD_FMR_FY_YEAR: int = 2026
HUD_FMR_XLSX_URL: str = (
    "https://www.huduser.gov/portal/datasets/fmr/fmr2026/FY26_FMRs.xlsx"
)
# HUD publishes Section 8 income limits as a public FY workbook (same pattern).
# Confirmed HTTP 200 on 2026-08-15: Section8-FY26.xlsx (~771 KiB).
HUD_IL_XLSX_URL: str = (
    "https://www.huduser.gov/portal/datasets/il/il26/Section8-FY26.xlsx"
)
# Official FY MTSP / LIHTC income-averaging workbook (50/60/80% by household size).
# Confirmed HTTP 200 on 2026-08-15. 80% limits are only in the income-averaging file;
# 50/60 match MTSP-Data-FY26.xlsx for Calcasieu / Lake Charles HMFA.
# Official FY MTSP / LIHTC income-averaging workbook (50/60/80% by household size).
# Confirmed HTTP 200 on 2026-08-15. 80% limits are only in the income-averaging file;
# 50/60 match MTSP-Data-FY26.xlsx for Calcasieu / Lake Charles HMFA.
HUD_MTSP_INCAVG_XLSX_URL: str = (
    "https://www.huduser.gov/portal/datasets/mtsp/mtsp26/MTSP-IncAvg-Data-FY26.xlsx"
)
# HUD Picture of Subsidized Households, Census 2020 tract/county extracts (no token).
# CORRECTION 2026-08-16: TRACT_AKMN_2024.zip 404s. Current files are xlsx named
# TRACT_AK_MN_{year}_2020census.xlsx. Louisiana is in the AK-MN split.
# 404 => BLOCKED_EXTERNAL, never fabricate.
HUD_PICTURE_YEAR: int = 2025
HUD_PICTURE_TRACT_AKMN_URL: str = (
    "https://www.huduser.gov/portal/datasets/pictures/files/TRACT_AK_MN_2025_2020census.xlsx"
)
HUD_PICTURE_TRACT_MOWY_URL: str = (
    "https://www.huduser.gov/portal/datasets/pictures/files/TRACT_MO_WY_2025_2020census.xlsx"
)
HUD_PICTURE_COUNTY_URL: str = (
    "https://www.huduser.gov/portal/datasets/pictures/files/COUNTY_2025_2020census.xlsx"
)
LIHTC_AMI_PERCENTS: tuple[int, ...] = (50, 60, 80)
LIHTC_BEDROOMS: tuple[int, ...] = (0, 1, 2, 3, 4)
MTSP_PERSONS: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8)

# ACS dual-path: Census API vs www2 summary files. Relative difference above
# this threshold is a parser failure, not a warning.
ACS_DUAL_PATH_REL_TOLERANCE: float = 0.01

DISCREPANCIES_FILENAME: str = "DISCREPANCIES.md"

# NRI county FeatureServer. hazards.fema.gov NRI zip is a 301 to RAPT; OpenFEMA table 404.
NRI_COUNTY_QUERY_URL: str = (
    "https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/"
    "National_Risk_Index_Counties/FeatureServer/0/query"
)

# HUD LIHTC public microdata zip. No HUD USER token. CDN requires a browser User-Agent.
LIHTC_ZIP_URL: str = "https://www.huduser.gov/portal/datasets/lihtc/LIHTCPUB.zip"

# IRS SOI county inflow CSV.
IRS_INFLOW_CSV_URL: str = "https://www.irs.gov/pub/irs-soi/countyinflow2223.csv"
# IRS SOI county outflow CSV (same vintage tag). Confirmed HTTP 200 on 2026-08-15.
IRS_OUTFLOW_CSV_URL: str = "https://www.irs.gov/pub/irs-soi/countyoutflow2223.csv"

# check-live overall populated/declared floor. A suite that is green on an empty
# store is a false pass.
CHECK_LIVE_MIN_COMPLETENESS: float = 0.60

# HUD QCT/DDA publication years and Treasury OZ designation window.
# FY2026 URLs are the current published paths; hosts may still CDN-block non-browser fetches.
HUD_QCT_FY_YEAR: int = 2026
HUD_DDA_FY_YEAR: int = 2026
TREASURY_OZ_START_YEAR: int = 2018
TREASURY_OZ_END_YEAR: int = 2047
# OpenFEMA $top cap for a county pull. 10k is below typical claim counts for a parish
# but keeps the adapter from downloading the national table. Paginate with $skip.
OPENFEMA_PAGE_SIZE: int = 10_000

# HUD MF preservation index. Href names are stable; dated filenames on the page move.
HUD_MF_PRESERVATION_INDEX_URL: str = "https://www.hud.gov/hud-partners/multifamily-preservation"
HUD_MF_PROPERTY_XLSX_URL: str = (
    "https://www.hud.gov/sites/dfiles/Housing/documents/activeportfoliopropdata.xlsx"
)
HUD_MF_CONTRACT_XLS_URL: str = (
    "https://www.hud.gov/sites/dfiles/Housing/documents/contractrenewaallcontracts.xls"
)

# CHAS 2018-2022 national tract CSV zip (summary level 140). Confirmed HTTP 200 2026-08-16.
HUD_CHAS_TRACT_ZIP_URL: str = "https://www.huduser.gov/portal/datasets/cp/2018thru2022-140-csv.zip"
HUD_CHAS_VINTAGE: str = "2018thru2022"
HUD_CHAS_PERIOD_START_YEAR: int = 2018
HUD_CHAS_PERIOD_END_YEAR: int = 2022

# Zillow Research CDN (HTML catalog blocks bots). Indexes, not a rent roll.
ZILLOW_ZORI_ZIP_CSV_URL: str = (
    "https://files.zillowstatic.com/research/public_csvs/zori/Zip_zori_uc_sfrcondomfr_sm_month.csv"
)
ZILLOW_ZHVI_ZIP_CSV_URL: str = (
    "https://files.zillowstatic.com/research/public_csvs/zhvi/"
    "Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv"
)
ZILLOW_SPARKLINE_MONTHS: int = 36

# OpenFEMA disasters + PA dollars.
FEMA_DECLARATIONS_URL: str = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
FEMA_PA_PROJECTS_URL: str = (
    "https://www.fema.gov/api/open/v2/PublicAssistanceFundedProjectsDetails"
)
FEMA_HA_OWNERS_URL: str = "https://www.fema.gov/api/open/v2/HousingAssistanceOwners"
# HIGH if county disaster declarations meet or exceed this count (documented, not a US median).
FEMA_DISASTER_COUNT_HIGH: int = 10
# HIGH if NOAA property damage (USD) meets or exceeds this amount.
NOAA_DAMAGE_HIGH_USD: int = 10_000_000
NOAA_DAMAGE_THOUSAND: int = 1_000
NOAA_DAMAGE_MILLION: int = 1_000_000
NOAA_DAMAGE_BILLION: int = 1_000_000_000
NOAA_STORM_YEARS: int = 20
NOAA_STORM_EVENTS_INDEX_URL: str = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
NOAA_DOWNLOAD_CONCURRENCY: int = 4

# Cap HUD MF Census geocodes for county rows missing lat/lon. Prefer subject ZIP/city first.
HUD_MF_MAX_GEOCODES: int = 40

# LEHD QWI county extract (not LODES). latest_release/{st}/qwi_{st}_sa_f_gc_ns_op_u.csv.gz.
QWI_LATEST_DIR: str = "https://lehd.ces.census.gov/data/qwi/latest_release"
QWI_COUNTY_FILE_TEMPLATE: str = "qwi_{st}_sa_f_gc_ns_op_u.csv.gz"

# HMDA Data Browser aggregations. actions_taken=1 is originated. Volume, not a rate.
HMDA_AGGREGATIONS_URL: str = "https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations"
HMDA_YEAR: int = 2025
HMDA_ACTION_ORIGINATED: str = "1"

# FDIC Summary of Deposits. Branch county is STCNTYBR. 2025 is populated for Calcasieu.
FDIC_SOD_URL: str = "https://api.fdic.gov/banks/sod"
FDIC_SOD_YEAR: int = 2025
FDIC_SOD_PAGE_SIZE: int = 10_000

# USDA RD Section 515/514 active projects. Dated xlsx is discovered from the index.
USDA_515_INDEX_URL: str = "https://www.sc.egov.usda.gov/data/MFH_section_515.html"
USDA_515_XLSX_FALLBACK_URL: str = (
    "https://www.sc.egov.usda.gov/data/files/MFH_Section_515/ActiveProjects/"
    "USDA_RD_MFH_Active_Projects-2026-07-17.xlsx"
)

# LaDOTD AADT polyline layer. 3-mile point query then nearest vertex.
LADOTD_AADT_QUERY_URL: str = (
    "https://maps.dotd.la.gov/road/rest/services/Roads_and_Highways_OpenData/FeatureServer/52/query"
)

# BLS OEWS (OES) public API. Area code is 7-digit CBSA (29340 → 0029340).
OES_POST_URL: str = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
OES_START_YEAR: int = 2024
OES_END_YEAR: int = 2026
OES_INDUSTRY_ALL: str = "000000"
OES_OCC_ALL: str = "000000"
OES_OCC_CONSTRUCTION: str = "470000"
OES_DATATYPE_EMPLOYMENT: str = "01"
OES_DATATYPE_MEDIAN_ANNUAL_WAGE: str = "13"

# Excel serial date window used when HUD .xls contract expirations are numeric.
EXCEL_EPOCH_YEAR: int = 1899
EXCEL_SERIAL_MIN: int = 20_000
EXCEL_SERIAL_MAX: int = 80_000

# Comp occupancy gap: HIGH when survey median occupancy exceeds subject by more than this many points.
COMP_OCCUPANCY_GAP_POINTS: int = 8
DEFAULT_HOLD_YEARS: int = 5
DEFAULT_SUBJECT_OCCUPANCY: str = "0.78"

# FIPS -> lowercase USPS abbreviation. LODES paths are /{st}/wac/{st}_wac_...
STATE_FIPS_TO_STUSAB: dict[str, str] = {
    "01": "al",
    "02": "ak",
    "04": "az",
    "05": "ar",
    "06": "ca",
    "08": "co",
    "09": "ct",
    "10": "de",
    "11": "dc",
    "12": "fl",
    "13": "ga",
    "15": "hi",
    "16": "id",
    "17": "il",
    "18": "in",
    "19": "ia",
    "20": "ks",
    "21": "ky",
    "22": "la",
    "23": "me",
    "24": "md",
    "25": "ma",
    "26": "mi",
    "27": "mn",
    "28": "ms",
    "29": "mo",
    "30": "mt",
    "31": "ne",
    "32": "nv",
    "33": "nh",
    "34": "nj",
    "35": "nm",
    "36": "ny",
    "37": "nc",
    "38": "nd",
    "39": "oh",
    "40": "ok",
    "41": "or",
    "42": "pa",
    "44": "ri",
    "45": "sc",
    "46": "sd",
    "47": "tn",
    "48": "tx",
    "49": "ut",
    "50": "vt",
    "51": "va",
    "53": "wa",
    "54": "wv",
    "55": "wi",
    "56": "wy",
    "72": "pr",
}
