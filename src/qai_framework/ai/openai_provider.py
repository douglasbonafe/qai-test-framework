"""OpenAI AI provider implementation."""

from __future__ import annotations

from openai import AsyncOpenAI

from qai_framework.ai.base_provider import AIProvider
from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import AIValidatorError


class OpenAIProvider(AIProvider):
    """AI provider backed by OpenAI models."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        api_key = self._settings.openai_api_key
        if api_key is None:
            raise AIValidatorError(
                "QAI_OPENAI_API_KEY is not set. "
                "Set it in .env or as an environment variable."
            )
        self._client = AsyncOpenAI(api_key=api_key.get_secret_value())

    @property
    def model_name(self) -> str:
        return self._settings.ai_model_openai

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Execute an OpenAI completion."""
        try:
            response = await self._client.chat.completions.create(
                model=self.model_name,
                max_tokens=self._settings.ai_max_tokens,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = response.choices[0].message.content
            return content or ""
        except Exception as exc:
            raise AIValidatorError(f"OpenAI API error: {exc}") from exc
