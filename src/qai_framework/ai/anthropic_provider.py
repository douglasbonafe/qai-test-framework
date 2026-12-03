"""Claude provider (optional: ``pip install 'qai-test-framework[anthropic]'``)."""

from __future__ import annotations

from typing import Any

from qai_framework.ai.base_provider import AIProvider
from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import AIProviderError, ConfigurationError

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider(AIProvider):
    """
    Calls the Claude Messages API.

    Server-side refusal fallbacks are enabled (``fallbacks="default"``), so a request the
    primary model declines is retried on a fallback model inside the same call. A response
    that still ends in a refusal, or contains no text, raises :class:`AIProviderError`.
    """

    def __init__(self, settings: Settings | None = None, client: Any = None) -> None:
        self._settings = settings or get_settings()
        if client is None:
            key = self._settings.anthropic_api_key
            if key is None:
                raise ConfigurationError(
                    "QAI_ANTHROPIC_API_KEY is not set; the LLM features need it."
                )
            try:
                import anthropic
            except ImportError as exc:
                raise ConfigurationError(
                    "The anthropic package is not installed: "
                    "pip install 'qai-test-framework[anthropic]'"
                ) from exc
            client = anthropic.AsyncAnthropic(api_key=key.get_secret_value())
        self._client = client

    @property
    def model_name(self) -> str:
        return self._settings.ai_model

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        try:
            message = await self._client.beta.messages.create(
                model=self.model_name,
                max_tokens=self._settings.ai_max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except Exception as exc:  # the SDK's error types are not importable without the extra
            raise AIProviderError(f"Claude API call failed: {exc}") from exc

        if message.stop_reason == "refusal":
            raise AIProviderError("Claude declined the request (stop_reason=refusal).")
        text = "".join(block.text for block in message.content if block.type == "text")
        if not text.strip():
            raise AIProviderError(f"Claude returned no text (stop_reason={message.stop_reason}).")
        return text
