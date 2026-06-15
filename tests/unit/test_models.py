"""Unit tests for Pydantic models."""

from __future__ import annotations

from datetime import datetime

import pytest

from qai_framework.core.models import (
    APIRequestConfig,
    APIResponse,
    FlakinessAnalysisResult,
    FlakinessVerdict,
    GraphQLRequest,
    GraphQLResponse,
    HTTPMethod,
    TestOutcome,
    TestRunRecord,
)


class TestAPIRequestConfig:
    def test_defaults(self):
        cfg = APIRequestConfig(url="https://example.com")
        assert cfg.method == HTTPMethod.GET
        assert cfg.headers == {}
        assert cfg.params == {}
        assert cfg.json_body is None
        assert cfg.timeout == 30.0

    def test_json_alias(self):
        cfg = APIRequestConfig(url="/path", json={"key": "val"})
        assert cfg.json_body == {"key": "val"}


class TestAPIResponse:
    def test_header_normalization(self):
        resp = APIResponse(
            status_code=200,
            headers={"Content-Type": "application/json", "X-ID": "123"},
            body={},
            elapsed_ms=50.0,
        )
        assert "content-type" in resp.headers
        assert resp.headers["x-id"] == "123"

    def test_timestamp_set_automatically(self):
        resp = APIResponse(status_code=200, headers={}, body={}, elapsed_ms=10.0)
        assert isinstance(resp.timestamp, datetime)


class TestGraphQLResponse:
    def test_is_success_with_data_no_errors(self):
        resp = GraphQLResponse(data={"field": "value"})
        assert resp.is_success is True
        assert resp.has_errors is False

    def test_has_errors_when_errors_present(self):
        resp = GraphQLResponse(data=None, errors=[{"message": "oops"}])
        assert resp.has_errors is True
        assert resp.is_success is False

    def test_not_success_when_data_none(self):
        resp = GraphQLResponse(data=None)
        assert resp.is_success is False


class TestFlakinessAnalysisResult:
    def test_pass_rate_calculation(self):
        result = FlakinessAnalysisResult(
            test_name="test_foo",
            verdict=FlakinessVerdict.FLAKY,
            confidence=0.9,
            reasoning="varies",
            run_count=10,
            pass_count=7,
            fail_count=3,
        )
        assert result.pass_rate == pytest.approx(0.7)

    def test_pass_rate_zero_when_no_runs(self):
        result = FlakinessAnalysisResult(
            test_name="test_bar",
            verdict=FlakinessVerdict.UNKNOWN,
            confidence=0.0,
            reasoning="no data",
            run_count=0,
            pass_count=0,
            fail_count=0,
        )
        assert result.pass_rate == 0.0
