"""Factory for creating AI providers based on configuration."""

from __future__ import annotations

from qai_framework.ai.anthropic_provider import AnthropicProvider
from qai_framework.ai.base_provider import AIProvider
from qai_framework.ai.openai_provider import OpenAIProvider
from qai_framework.core.config import AIProvider as AIProviderEnum
from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import ConfigurationError


class AIProviderFactory:
    """
    Creates the appropriate AIProvider based on configuration.

    Satisfies OCP: add new providers by registering them in _REGISTRY
    without modifying existing code.
    """

    _REGISTRY: dict[AIProviderEnum, type[AIProvider]] = {
        AIProviderEnum.ANTHROPIC: AnthropicProvider,
        AIProviderEnum.OPENAI: OpenAIProvider,
    }

    @classmethod
    def create(cls, settings: Settings | None = None) -> AIProvider:
        """Instantiate and return the configured AI provider."""
        cfg = settings or get_settings()
        provider_cls = cls._REGISTRY.get(cfg.ai_provider)
        if provider_cls is None:
            raise ConfigurationError(
                f"Unsupported AI provider: {cfg.ai_provider}. "
                f"Valid options: {list(cls._REGISTRY)}"
            )
        return provider_cls(settings=cfg)
