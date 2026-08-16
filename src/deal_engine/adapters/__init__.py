"""Adapter factory. Concrete adapters are registered here as they land."""

from __future__ import annotations

import httpx

from deal_engine.adapters.bls_laus import BlsLausAdapter
from deal_engine.adapters.bls_oes import BlsOesAdapter
from deal_engine.adapters.bls_qcew import BlsQcewAdapter
from deal_engine.adapters.census_acs import CensusACSAdapter
from deal_engine.adapters.census_bps import CensusBpsAdapter
from deal_engine.adapters.census_geocoder import CensusGeocoderAdapter
from deal_engine.adapters.census_pep import CensusPEPAdapter
from deal_engine.adapters.epa_echo import EpaEchoAdapter
from deal_engine.adapters.fdic_sod import FdicSodAdapter
from deal_engine.adapters.fema_disasters import FemaDisastersAdapter
from deal_engine.adapters.fema_nfhl import FemaNfhlAdapter
from deal_engine.adapters.fema_nfip import FemaNfipAdapter
from deal_engine.adapters.fema_nri import FemaNriAdapter
from deal_engine.adapters.fred import FredAdapter
from deal_engine.adapters.hmda import HmdaAdapter
from deal_engine.adapters.hud import HudFmrAdapter, HudIlAdapter
from deal_engine.adapters.hud_basis import (
    HudDdaAdapter,
    HudQctAdapter,
    HudSafmrAdapter,
    TreasuryOzAdapter,
)
from deal_engine.adapters.hud_chas import HudChasAdapter
from deal_engine.adapters.hud_lihtc import HudLihtcAdapter
from deal_engine.adapters.hud_mf_section8 import HudMfSection8Adapter
from deal_engine.adapters.hud_picture import HudPictureSubsidizedAdapter
from deal_engine.adapters.irs_migration import IrsMigrationAdapter
from deal_engine.adapters.ladotd_aadt import LadotdAadtAdapter
from deal_engine.adapters.lehd_lodes import LehdLodesAdapter
from deal_engine.adapters.lehd_qwi import LehdQwiAdapter
from deal_engine.adapters.lhc_pipeline import LhcPipelineAdapter
from deal_engine.adapters.noaa_storm_events import NoaaStormEventsAdapter
from deal_engine.adapters.pending import BeaRegionalAdapter, HudUspsVacancyAdapter
from deal_engine.adapters.planetary_computer import PlanetaryComputerAdapter
from deal_engine.adapters.protocol import Adapter
from deal_engine.adapters.registry import AdapterRegistry, build_registry
from deal_engine.adapters.usda_rd_515 import UsdaRd515Adapter
from deal_engine.adapters.usgs_elevation import UsgsElevationAdapter
from deal_engine.adapters.zillow_research import ZillowResearchAdapter
from deal_engine.settings import Settings, get_settings


def create_adapters(
    client: httpx.AsyncClient,
    *,
    settings: Settings | None = None,
) -> list[Adapter]:
    cfg = settings or get_settings()
    adapters: list[Adapter] = [
        CensusGeocoderAdapter(client),
        CensusACSAdapter(client, cfg.census_api_key),
        CensusPEPAdapter(client, cfg.census_api_key),
        CensusBpsAdapter(client),
        BlsQcewAdapter(client),
        BlsLausAdapter(client, cfg.bls_api_key),
        BlsOesAdapter(client, cfg.bls_api_key),
        BeaRegionalAdapter(client, cfg.bea_api_key),
        HudFmrAdapter(client, cfg.hud_user_token),
        HudIlAdapter(client, cfg.hud_user_token),
        HudUspsVacancyAdapter(client, cfg.hud_user_token),
        HudLihtcAdapter(client),
        HudPictureSubsidizedAdapter(client, cfg.hud_user_token),
        HudMfSection8Adapter(client),
        HudChasAdapter(client),
        ZillowResearchAdapter(client),
        FemaNfhlAdapter(client),
        FemaNriAdapter(client),
        FemaNfipAdapter(client),
        FemaDisastersAdapter(client),
        NoaaStormEventsAdapter(client),
        HudQctAdapter(client),
        HudDdaAdapter(client),
        TreasuryOzAdapter(client),
        HudSafmrAdapter(client),
        LhcPipelineAdapter(client),
        EpaEchoAdapter(client),
        UsgsElevationAdapter(client),
        LehdLodesAdapter(client),
        LehdQwiAdapter(client),
        HmdaAdapter(client),
        FdicSodAdapter(client),
        UsdaRd515Adapter(client),
        LadotdAadtAdapter(client),
        IrsMigrationAdapter(client),
        PlanetaryComputerAdapter(client),
        FredAdapter(client, cfg.fred_api_key),
    ]
    return adapters


def create_registry(
    client: httpx.AsyncClient,
    *,
    settings: Settings | None = None,
) -> AdapterRegistry:
    return build_registry(create_adapters(client, settings=settings))
