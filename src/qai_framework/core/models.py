"""Pydantic models for requests, responses, run history and analysis results."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _now() -> datetime:
    return datetime.now(UTC)


class HTTPMethod(StrEnum):
    """Supported HTTP methods."""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"

    @property
    def is_idempotent(self) -> bool:
        """GET, PUT and DELETE can be repeated without changing the outcome (RFC 9110)."""
        return self in {HTTPMethod.GET, HTTPMethod.PUT, HTTPMethod.DELETE}


class APIRequestConfig(BaseModel):
    """Configuration for a single API request."""

    model_config = ConfigDict(populate_by_name=True)

    url: str
    method: HTTPMethod = HTTPMethod.GET
    headers: dict[str, str] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    json_body: Any = Field(default=None, alias="json")
    timeout: float | None = None


class APIResponse(BaseModel):
    """Captured API response."""

    status_code: int
    headers: dict[str, str]
    body: Any
    elapsed_ms: float
    attempts: int = 1
    timestamp: datetime = Field(default_factory=_now)

    @field_validator("headers", mode="before")
    @classmethod
    def normalize_headers(cls, v: Any) -> Any:
        """Lower-case header names so lookups do not depend on server casing."""
        if isinstance(v, dict):
            return {str(k).lower(): str(val) for k, val in v.items()}
        return v


class GraphQLRequest(BaseModel):
    """GraphQL query or mutation."""

    query: str
    variables: dict[str, Any] = Field(default_factory=dict)
    operation_name: str | None = None


class GraphQLResponse(BaseModel):
    """GraphQL response with optional errors."""

    data: dict[str, Any] | None = None
    errors: list[dict[str, Any]] | None = None
    extensions: dict[str, Any] | None = None
    elapsed_ms: float = 0.0

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)

    @property
    def is_success(self) -> bool:
        return self.data is not None and not self.has_errors


class TestOutcome(StrEnum):
    """Outcome of one test execution."""

    __test__ = False  # not a pytest test class

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"


class TestRunRecord(BaseModel):
    """One execution of one test, as stored in the run history."""

    __test__ = False

    test_name: str
    outcome: TestOutcome
    duration_ms: float = Field(ge=0.0)
    error_message: str | None = None
    timestamp: datetime = Field(default_factory=_now)
    commit: str | None = None
    environment: str | None = None


class FlakinessVerdict(StrEnum):
    """Classification of a test's run history."""

    STABLE = "stable"
    BROKEN = "broken"
    FLAKY = "flaky"
    INTERMITTENT = "intermittent"
    ENVIRONMENT_DEPENDENT = "environment_dependent"
    INSUFFICIENT_DATA = "insufficient_data"


class FlakinessAnalysisResult(BaseModel):
    """Verdict for one test, with the evidence behind it."""

    test_name: str
    verdict: FlakinessVerdict
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    patterns_detected: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    run_count: int = Field(ge=0)
    pass_count: int = Field(ge=0)
    fail_count: int = Field(ge=0)
    needs_investigation: bool = False
    source: Literal["heuristic", "llm"] = "heuristic"

    @property
    def pass_rate(self) -> float:
        if self.run_count == 0:
            return 0.0
        return self.pass_count / self.run_count


class GeneratedTestCase(BaseModel):
    """A test case proposed by the LLM test generator."""

    title: str
    description: str
    test_code: str
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    tags: list[str] = Field(default_factory=list)
    rationale: str = ""
    covers_scenario: str = ""


class TestGenerationResult(BaseModel):
    """Result of LLM test generation for one endpoint."""

    __test__ = False

    source_description: str
    generated_cases: list[GeneratedTestCase]
    rejected_cases: list[str] = Field(default_factory=list)
    coverage_gaps: list[str] = Field(default_factory=list)
