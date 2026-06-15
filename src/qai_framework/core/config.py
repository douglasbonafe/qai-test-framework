"""Framework configuration using pydantic-settings."""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AIProvider(str, Enum):
    """Supported AI providers for analysis."""

    ANTHROPIC = "anthropic"
    OPENAI = "openai"


class Settings(BaseSettings):
    """
    QAI Framework settings loaded from environment variables or .env file.

    All settings can be overridden via environment variables prefixed with QAI_.
    Example: QAI_AI_PROVIDER=openai
    """

    model_config = SettingsConfigDict(
        env_prefix="QAI_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # AI provider settings
    ai_provider: AIProvider = Field(
        default=AIProvider.ANTHROPIC,
        description="AI provider used for flakiness analysis and test generation",
    )
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        description="Anthropic API key (required if ai_provider=anthropic)",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        description="OpenAI API key (required if ai_provider=openai)",
    )
    ai_model_anthropic: str = Field(
        default="claude-3-5-haiku-20241022",
        description="Anthropic model for AI analysis",
    )
    ai_model_openai: str = Field(
        default="gpt-4o-mini",
        description="OpenAI model for AI analysis",
    )
    ai_max_tokens: int = Field(
        default=2048,
        description="Max tokens for AI responses",
    )

    # API client settings
    default_timeout: float = Field(default=30.0, description="Default HTTP timeout in seconds")
    default_retries: int = Field(default=3, description="Default number of retries on failure")
    default_retry_delay: float = Field(default=1.0, description="Seconds between retries")

    # Flakiness detection settings
    flakiness_min_runs: int = Field(
        default=5,
        description="Minimum runs required before AI flakiness analysis",
    )
    flakiness_threshold: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="Pass rate below this triggers flakiness investigation",
    )
    flakiness_history_file: str = Field(
        default=".qai_run_history.json",
        description="File path for storing test run history",
    )

    # Test generation settings
    test_generation_max_cases: int = Field(
        default=10,
        description="Max test cases to generate per endpoint/schema",
    )

    # Logging / output
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")
    rich_output: bool = Field(default=True, description="Enable Rich terminal output")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
