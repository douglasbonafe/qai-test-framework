"""
Root conftest.py — session-scoped fixtures shared across all tests.

Fixtures follow SOLID principles:
- Each fixture has a single responsibility
- Clients are injected via parameters (DIP)
- Extending: add fixtures here or in subpackage conftest.py files
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio

from qai_framework.api.client import HTTPAPIClient
from qai_framework.api.graphql_client import GraphQLClient
from qai_framework.core.config import Settings


# ---------------------------------------------------------------------------
# Settings fixture
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def qai_settings() -> Settings:
    """Return the framework Settings instance for the test session."""
    return Settings()


# ---------------------------------------------------------------------------
# HTTP client fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session")
async def http_client() -> AsyncGenerator[HTTPAPIClient, None]:
    """
    Session-scoped async HTTP client.

    Uses httpbin.org for example tests. Override base_url in your own
    conftest.py or via QAI_ environment variables.
    """
    async with HTTPAPIClient(base_url="https://httpbin.org") as client:
        yield client


@pytest_asyncio.fixture(scope="function")
async def http_client_function() -> AsyncGenerator[HTTPAPIClient, None]:
    """Function-scoped HTTP client for tests that need isolation."""
    async with HTTPAPIClient(base_url="https://httpbin.org") as client:
        yield client


# ---------------------------------------------------------------------------
# GraphQL client fixture
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session")
async def graphql_client() -> AsyncGenerator[GraphQLClient, None]:
    """
    Session-scoped GraphQL client.

    Points to the public SpaceX GraphQL API as a demo target.
    Override the endpoint in your own conftest.py.
    """
    async with GraphQLClient(endpoint="https://spacex-production.up.railway.app/") as client:
        yield client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def assert_status():
    """
    Factory fixture that returns a helper for asserting HTTP status codes.

    Usage:
        async def test_something(http_client, assert_status):
            resp = await http_client.get("/get")
            assert_status(resp, 200)
    """

    def _check(response: Any, expected: int) -> None:
        assert response.status_code == expected, (
            f"Expected status {expected}, got {response.status_code}. "
            f"Body: {response.body}"
        )

    return _check


@pytest.fixture
def assert_graphql_success():
    """
    Factory fixture that asserts a GraphQL response has no errors.

    Usage:
        async def test_query(graphql_client, assert_graphql_success):
            resp = await graphql_client.query("{ __typename }")
            assert_graphql_success(resp)
    """

    def _check(response: Any) -> None:
        assert not response.has_errors, f"GraphQL errors: {response.errors}"
        assert response.data is not None, "GraphQL response has no data"

    return _check
