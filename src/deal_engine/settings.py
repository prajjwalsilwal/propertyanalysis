"""Runtime settings from environment. Missing keys are empty, never invented."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = Field(
        default="postgresql+psycopg://deal:deal@localhost:55432/deal_engine",
        alias="DATABASE_URL",
    )
    census_api_key: str = Field(default="", alias="CENSUS_API_KEY")
    hud_user_token: str = Field(default="", alias="HUD_USER_TOKEN")
    bea_api_key: str = Field(default="", alias="BEA_API_KEY")
    bls_api_key: str = Field(default="", alias="BLS_API_KEY")
    fred_api_key: str = Field(default="", alias="FRED_API_KEY")


def get_settings() -> Settings:
    return Settings()


CREDENTIAL_ENV_KEYS: tuple[str, ...] = (
    "CENSUS_API_KEY",
    "HUD_USER_TOKEN",
    "BEA_API_KEY",
    "BLS_API_KEY",
    "FRED_API_KEY",
)

# Completeness never certifies production-ready. These three must all be present
# or the ingest run is DEGRADED regardless of populated fraction.
PRODUCTION_CREDENTIAL_ENV_KEYS: tuple[str, ...] = (
    "CENSUS_API_KEY",
    "HUD_USER_TOKEN",
    "BEA_API_KEY",
)


def credentials_present(env_path: Path | None = None) -> bool:
    """True when .env or the process env has at least one API credential."""
    import os

    path = env_path or Path(".env")
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            if key.strip() in CREDENTIAL_ENV_KEYS and value.strip().strip("\"'"):
                return True
    return any(os.environ.get(key, "").strip() for key in CREDENTIAL_ENV_KEYS)


def missing_production_credentials(settings: Settings | None = None) -> list[str]:
    """Env names among the production trio that are empty."""
    cfg = settings or get_settings()
    mapping = {
        "CENSUS_API_KEY": cfg.census_api_key,
        "HUD_USER_TOKEN": cfg.hud_user_token,
        "BEA_API_KEY": cfg.bea_api_key,
    }
    return [name for name, value in mapping.items() if not value.strip()]
