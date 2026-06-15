"""GraphQL-specific fixtures."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest_asyncio

from qai_framework.api.graphql_client import GraphQLClient

SPACEX_ENDPOINT = "https://spacex-production.up.railway.app/"


@pytest_asyncio.fixture(scope="module")
async def spacex_client() -> AsyncGenerator[GraphQLClient, None]:
    """GraphQL client targeting the public SpaceX API."""
    async with GraphQLClient(endpoint=SPACEX_ENDPOINT) as client:
        yield client
