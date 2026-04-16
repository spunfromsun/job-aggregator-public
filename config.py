from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Adzuna — https://developer.adzuna.com/signup
    adzuna_app_id: str = ""
    adzuna_api_key: str = ""

    # Reed — https://www.reed.co.uk/developers
    reed_api_key: str = ""

    # Service config
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"


settings = Settings()
