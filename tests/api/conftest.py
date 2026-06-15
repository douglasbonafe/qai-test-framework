"""API-specific fixtures."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest_asyncio

from qai_framework.api.client import HTTPAPIClient


@pytest_asyncio.fixture(scope="module")
async def httpbin_client() -> AsyncGenerator[HTTPAPIClient, None]:
    """Module-scoped client targeting httpbin.org for API test suite."""
    async with HTTPAPIClient(
        base_url="https://httpbin.org",
        default_headers={"X-Test-Suite": "qai-framework"},
    ) as client:
        yield client
