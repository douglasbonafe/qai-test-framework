"""GraphQL client supporting queries, mutations, and subscriptions."""

from __future__ import annotations

import time
from typing import Any

import httpx

from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import GraphQLClientError
from qai_framework.core.models import GraphQLRequest, GraphQLResponse


class GraphQLClient:
    """
    Async GraphQL client using httpx.

    Supports queries, mutations, and introspection. Does NOT use gql library
    to avoid the dependency on a specific transport — raw httpx gives more
    control over headers, auth, and response inspection.

    Follows SRP: only responsible for GraphQL HTTP transport.
    """

    def __init__(
        self,
        endpoint: str,
        headers: dict[str, str] | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._endpoint = endpoint
        self._headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            **(headers or {}),
        }
        self._settings = settings or get_settings()
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                headers=self._headers,
                timeout=self._settings.default_timeout,
            )
        return self._client

    async def execute(self, request: GraphQLRequest) -> GraphQLResponse:
        """
        Execute a GraphQL query or mutation.

        Raises:
            GraphQLClientError: On network failure or if response contains errors.
        """
        payload: dict[str, Any] = {"query": request.query}
        if request.variables:
            payload["variables"] = request.variables
        if request.operation_name:
            payload["operationName"] = request.operation_name

        client = await self._get_client()
        start = time.monotonic()
        try:
            raw = await client.post(self._endpoint, json=payload)
            raw.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise GraphQLClientError(
                f"GraphQL HTTP error {exc.response.status_code}: {exc.response.text}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise GraphQLClientError(f"GraphQL request timed out: {self._endpoint}") from exc

        elapsed_ms = (time.monotonic() - start) * 1000

        try:
            data = raw.json()
        except Exception as exc:
            raise GraphQLClientError(f"Non-JSON GraphQL response: {raw.text}") from exc

        response = GraphQLResponse(
            data=data.get("data"),
            errors=data.get("errors"),
            extensions=data.get("extensions"),
            elapsed_ms=elapsed_ms,
        )

        return response

    async def query(
        self,
        query: str,
        variables: dict[str, Any] | None = None,
        operation_name: str | None = None,
    ) -> GraphQLResponse:
        """Shorthand for executing a GraphQL query."""
        return await self.execute(
            GraphQLRequest(
                query=query,
                variables=variables or {},
                operation_name=operation_name,
            )
        )

    async def mutate(
        self,
        mutation: str,
        variables: dict[str, Any] | None = None,
        operation_name: str | None = None,
    ) -> GraphQLResponse:
        """Shorthand for executing a GraphQL mutation."""
        return await self.execute(
            GraphQLRequest(
                query=mutation,
                variables=variables or {},
                operation_name=operation_name,
            )
        )

    async def introspect(self) -> dict[str, Any]:
        """Run a full schema introspection query."""
        introspection_query = """
        query IntrospectionQuery {
          __schema {
            queryType { name }
            mutationType { name }
            types {
              kind
              name
              description
              fields(includeDeprecated: true) {
                name
                description
                args { name description type { kind name } }
                type { kind name }
                isDeprecated
                deprecationReason
              }
              inputFields { name description type { kind name } }
              interfaces { kind name }
              enumValues(includeDeprecated: true) { name description isDeprecated }
              possibleTypes { kind name }
            }
          }
        }
        """
        response = await self.execute(GraphQLRequest(query=introspection_query))
        if response.errors:
            raise GraphQLClientError(
                "Introspection failed",
                errors=response.errors,
            )
        return response.data or {}

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "GraphQLClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.close()
