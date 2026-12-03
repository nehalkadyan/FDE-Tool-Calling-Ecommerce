"""
backend/config.py - Centralized, environment-driven application settings.
"""

from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_ENV: str = "development"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    DB_PATH: str = "resolution_agent.db"

    AGENT_TIMEOUT_SECONDS: float = 35.0
    RATE_LIMIT_MAX_REQUESTS: int = 20
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    SESSION_TTL_SECONDS: int = 1800
    MAX_SESSIONS: int = 500
    ENABLE_DEMO_RESET: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def is_reset_enabled(self) -> bool:
        return self.APP_ENV.lower() != "production" and self.ENABLE_DEMO_RESET


@lru_cache
def get_settings() -> Settings:
    return Settings()
