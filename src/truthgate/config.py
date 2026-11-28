"""Configuration management for TruthGate loaded from .env and environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel, Field


def load_env(env_file: str | Path | None = None) -> None:
    """Load environment variables from a .env file if present."""
    if env_file is not None:
        load_dotenv(dotenv_path=env_file, override=False)
    else:
        load_dotenv(override=False)


class TruthGateConfig(BaseModel):
    """Runtime configuration for TruthGate."""

    default_max_age_days: int = Field(default=90, ge=1)
    min_independent_sources: int = Field(default=2, ge=1)
    llm_model: str = Field(default="gemini/gemini-2.5-flash")
    tavily_api_key: str | None = Field(default=None)
    db_path: str = Field(default=".truthgate/index.db")
    http_timeout: float = Field(default=10.0, gt=0)
    max_search_results: int = Field(default=8, ge=1)

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> "TruthGateConfig":
        """Create configuration from environment variables (and optional .env file)."""
        load_env(env_file)
        return cls(
            default_max_age_days=int(os.getenv("DEFAULT_MAX_AGE_DAYS", "90")),
            min_independent_sources=int(os.getenv("MIN_INDEPENDENT_SOURCES", "2")),
            llm_model=os.getenv("LLM_MODEL", "gemini/gemini-2.5-flash"),
            tavily_api_key=os.getenv("TAVILY_API_KEY") or None,
            db_path=os.getenv("TRUTHGATE_DB_PATH", ".truthgate/index.db"),
            http_timeout=float(os.getenv("TRUTHGATE_HTTP_TIMEOUT", "10.0")),
            max_search_results=int(os.getenv("TRUTHGATE_MAX_SEARCH_RESULTS", "8")),
        )


def get_config() -> TruthGateConfig:
    """Return a TruthGateConfig instance loaded from the current environment."""
    return TruthGateConfig.from_env()
