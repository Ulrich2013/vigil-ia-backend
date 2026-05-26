"""vigil-ia / app/core/config.py"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name:               str = "Vigil IA"
    app_version:            str = "1.0.0"
    api_prefix:             str = "/api/v1"
    environment:            str = "vigil-ia-sqlite"
    seed_client_count:      int = 350
    seed_transaction_count: int = 5_000
    seed_random_seed:       int = 42
    alert_threshold:        int = 30
    critical_threshold:     int = 80

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
