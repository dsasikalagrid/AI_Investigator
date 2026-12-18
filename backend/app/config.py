"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the investigator backend."""

    database_url: str = "sqlite:///./investigator.db"
    app_env: str = "local"
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )


def get_settings() -> Settings:
    """Build Settings from environment variables with safe local defaults."""
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./investigator.db"),
        app_env=os.getenv("APP_ENV", "local"),
    )

