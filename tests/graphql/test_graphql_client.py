"""Tests for GraphQLClient against the public SpaceX GraphQL API."""

from __future__ import annotations

import pytest

from qai_framework.api.graphql_client import GraphQLClient
from qai_framework.core.exceptions import GraphQLClientError


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_simple_query_succeeds(spacex_client: GraphQLClient, assert_graphql_success) -> None:
    """A basic __typename introspection query should succeed."""
    response = await spacex_client.query("{ __typename }")
    assert_graphql_success(response)


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_query_returns_data(spacex_client: GraphQLClient) -> None:
    """Query for company info should return non-null data."""
    query = """
    query {
      company {
        name
        ceo
        founded
      }
    }
    """
    response = await spacex_client.query(query)
    assert response.is_success
    company = response.data.get("company", {})
    assert company.get("name") is not None
    assert isinstance(company.get("founded"), int)


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_query_with_variables(spacex_client: GraphQLClient) -> None:
    """Query with variables should inject them correctly."""
    query = """
    query GetRockets($limit: Int) {
      rockets(limit: $limit) {
        id
        name
        country
      }
    }
    """
    response = await spacex_client.query(query, variables={"limit": 2})
    assert response.is_success
    rockets = response.data.get("rockets", [])
    assert len(rockets) <= 2
    assert all("name" in r for r in rockets)


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_elapsed_ms_positive(spacex_client: GraphQLClient) -> None:
    """Response elapsed_ms should be a positive float."""
    response = await spacex_client.query("{ __typename }")
    assert response.elapsed_ms > 0


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_invalid_field_returns_error(spacex_client: GraphQLClient) -> None:
    """Querying a non-existent field should return GraphQL errors."""
    response = await spacex_client.query("{ nonExistentField { id } }")
    assert response.has_errors
    assert response.errors is not None and len(response.errors) > 0


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_client_error_on_bad_endpoint() -> None:
    """Connecting to a non-existent endpoint should raise GraphQLClientError."""
    async with GraphQLClient(endpoint="https://localhost:9999/graphql") as client:
        with pytest.raises(GraphQLClientError):
            await client.query("{ __typename }")


@pytest.mark.graphql
@pytest.mark.asyncio
async def test_introspection_returns_schema(spacex_client: GraphQLClient) -> None:
    """Full introspection should return a schema with types."""
    schema = await spacex_client.introspect()
    assert "__schema" in schema
    assert "types" in schema["__schema"]
    assert len(schema["__schema"]["types"]) > 0
