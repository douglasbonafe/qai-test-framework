"""Custom exceptions for the QAI Test Framework."""

from __future__ import annotations


class QAIFrameworkError(Exception):
    """Base exception for all framework errors."""


class APIClientError(QAIFrameworkError):
    """Raised when an API request fails unexpectedly."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GraphQLClientError(QAIFrameworkError):
    """Raised when a GraphQL request fails or returns errors."""

    def __init__(self, message: str, errors: list[dict] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


class AIValidatorError(QAIFrameworkError):
    """Raised when the AI validator cannot complete analysis."""


class ConfigurationError(QAIFrameworkError):
    """Raised when required configuration is missing or invalid."""


class FlakinessAnalysisError(QAIFrameworkError):
    """Raised when flakiness analysis cannot be performed."""
