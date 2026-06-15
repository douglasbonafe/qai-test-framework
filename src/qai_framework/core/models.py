"""Pydantic models for requests, responses, and AI analysis results."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class HTTPMethod(str, Enum):
    """Supported HTTP methods."""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class FlakinessVerdict(str, Enum):
    """AI verdict on test flakiness."""

    STABLE = "stable"
    FLAKY = "flaky"
    INTERMITTENT = "intermittent"
    ENVIRONMENT_DEPENDENT = "environment_dependent"
    UNKNOWN = "unknown"


class TestOutcome(str, Enum):
    """Possible test run outcomes."""

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"


class APIRequestConfig(BaseModel):
    """Configuration for a single API request."""

    url: str
    method: HTTPMethod = HTTPMethod.GET
    headers: dict[str, str] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    json_body: dict[str, Any] | None = Field(default=None, alias="json")
    timeout: float = 30.0

    model_config = {"populate_by_name": True}


class APIResponse(BaseModel):
    """Captured API response for analysis."""

    status_code: int
    headers: dict[str, str]
    body: Any
    elapsed_ms: float
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("headers", mode="before")
    @classmethod
    def normalize_headers(cls, v: Any) -> dict[str, str]:
        """Normalize header keys to lowercase."""
        if isinstance(v, dict):
            return {k.lower(): str(val) for k, val in v.items()}
        return v


class GraphQLRequest(BaseModel):
    """GraphQL query/mutation request."""

    query: str
    variables: dict[str, Any] = Field(default_factory=dict)
    operation_name: str | None = None


class GraphQLResponse(BaseModel):
    """GraphQL response with optional errors."""

    data: dict[str, Any] | None = None
    errors: list[dict[str, Any]] | None = None
    extensions: dict[str, Any] | None = None
    elapsed_ms: float = 0.0
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    @property
    def has_errors(self) -> bool:
        """Return True if GraphQL returned errors."""
        return bool(self.errors)

    @property
    def is_success(self) -> bool:
        """Return True if response has data and no errors."""
        return self.data is not None and not self.has_errors


class TestRunRecord(BaseModel):
    """Record of a single test execution."""

    test_id: str
    test_name: str
    outcome: TestOutcome
    duration_ms: float
    error_message: str | None = None
    traceback: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = Field(default_factory=dict)


class FlakinessAnalysisResult(BaseModel):
    """AI-generated flakiness analysis for a test."""

    test_name: str
    verdict: FlakinessVerdict
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    patterns_detected: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    run_count: int
    pass_count: int
    fail_count: int

    @property
    def pass_rate(self) -> float:
        """Return the ratio of passed runs."""
        if self.run_count == 0:
            return 0.0
        return self.pass_count / self.run_count


class GeneratedTestCase(BaseModel):
    """AI-generated test case suggestion."""

    title: str
    description: str
    test_code: str
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    tags: list[str] = Field(default_factory=list)
    rationale: str
    covers_scenario: str


class TestGenerationResult(BaseModel):
    """Result of AI test case generation for an endpoint/schema."""

    source_description: str
    generated_cases: list[GeneratedTestCase]
    coverage_gaps: list[str]
    total_suggested: int
