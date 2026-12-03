"""Exceptions raised by the framework."""

from __future__ import annotations

from typing import Any


class QAIFrameworkError(Exception):
    """Base exception for all framework errors."""


class APIClientError(QAIFrameworkError):
    """An HTTP request could not be completed."""

    def __init__(self, message: str, attempts: int = 1) -> None:
        super().__init__(message)
        self.attempts = attempts


class GraphQLClientError(QAIFrameworkError):
    """A GraphQL request failed at the transport level or returned errors."""

    def __init__(self, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


class AIProviderError(QAIFrameworkError):
    """The LLM provider failed or returned an unusable answer."""


class ConfigurationError(QAIFrameworkError):
    """Required configuration is missing or invalid."""


class HistoryError(QAIFrameworkError):
    """The run-history file cannot be read."""
