"""Runtime settings from environment. Missing keys are empty, never invented."""

from __future__ import annotations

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
        default="postgresql+psycopg://deal:deal@localhost:5432/deal_engine",
        alias="DATABASE_URL",
    )
    census_api_key: str = Field(default="", alias="CENSUS_API_KEY")
    hud_user_token: str = Field(default="", alias="HUD_USER_TOKEN")
    bea_api_key: str = Field(default="", alias="BEA_API_KEY")
    bls_api_key: str = Field(default="", alias="BLS_API_KEY")


def get_settings() -> Settings:
    return Settings()
