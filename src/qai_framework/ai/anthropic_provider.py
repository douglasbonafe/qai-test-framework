"""Anthropic (Claude) AI provider implementation."""

from __future__ import annotations

import anthropic

from qai_framework.ai.base_provider import AIProvider
from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import AIValidatorError


class AnthropicProvider(AIProvider):
    """AI provider backed by Anthropic Claude models."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        api_key = self._settings.anthropic_api_key
        if api_key is None:
            raise AIValidatorError(
                "QAI_ANTHROPIC_API_KEY is not set. "
                "Set it in .env or as an environment variable."
            )
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key.get_secret_value()
        )

    @property
    def model_name(self) -> str:
        return self._settings.ai_model_anthropic

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Execute a Claude completion."""
        try:
            message = await self._client.messages.create(
                model=self.model_name,
                max_tokens=self._settings.ai_max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            return message.content[0].text  # type: ignore[union-attr]
        except anthropic.APIError as exc:
            raise AIValidatorError(f"Anthropic API error: {exc}") from exc
