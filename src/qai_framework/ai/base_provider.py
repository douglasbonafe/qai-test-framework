"""LLM provider interface and helpers shared by the LLM features."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

from qai_framework.core.exceptions import AIProviderError


class AIProvider(ABC):
    """Anything that turns a system prompt and a user prompt into text."""

    @abstractmethod
    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Return the model's text answer."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Identifier of the model being used."""


_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(?P<body>.*?)\n\s*```\s*$", re.DOTALL)


def parse_json_object(raw: str) -> dict[str, Any]:
    """Parse a JSON object from a model answer, tolerating one surrounding code fence."""
    match = _FENCE.match(raw)
    text = match.group("body") if match else raw.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIProviderError(f"Model returned non-JSON output: {raw[:200]!r}") from exc
    if not isinstance(data, dict):
        raise AIProviderError(f"Model returned JSON that is not an object: {raw[:200]!r}")
    return data
