"""Abstract AI provider interface (ISP + DIP)."""

from __future__ import annotations

from abc import ABC, abstractmethod


class AIProvider(ABC):
    """
    Abstract AI provider.

    Concrete implementations (Anthropic, OpenAI) depend on this abstraction,
    not on specific SDK details. Satisfies DIP and ISP.
    """

    @abstractmethod
    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        """
        Send a completion request to the AI provider.

        Args:
            system_prompt: Instructions for the model's role.
            user_prompt: The specific request or data to analyze.

        Returns:
            The model's text response.
        """
        raise NotImplementedError

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Return the model identifier being used."""
        raise NotImplementedError
