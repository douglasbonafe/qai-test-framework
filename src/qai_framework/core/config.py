"""Framework configuration (environment variables prefixed with ``QAI_``)."""

from __future__ import annotations

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Settings loaded from ``QAI_*`` environment variables or a ``.env`` file.

    Example: ``QAI_FLAKINESS_MIN_RUNS=10``.
    """

    model_config = SettingsConfigDict(
        env_prefix="QAI_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Optional LLM features (flakiness review, test generation)
    anthropic_api_key: SecretStr | None = Field(default=None)
    ai_model: str = Field(default="claude-opus-5-5")
    ai_max_tokens: int = Field(default=16000, gt=0)

    # HTTP clients
    default_timeout: float = Field(default=30.0, gt=0)
    default_retries: int = Field(default=2, ge=0, description="Retries after the first attempt")
    default_retry_delay: float = Field(default=0.5, ge=0, description="Base backoff in seconds")

    # Flakiness analysis
    flakiness_min_runs: int = Field(default=5, ge=1)
    flakiness_threshold: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="A pass rate below this marks the test for investigation",
    )
    flakiness_history_file: str = Field(default=".qai_run_history.json")

    # Test generation
    test_generation_max_cases: int = Field(default=10, ge=1)


def get_settings() -> Settings:
    """Return settings read from the current environment."""
    return Settings()
