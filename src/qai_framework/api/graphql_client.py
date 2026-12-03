"""Async GraphQL-over-HTTP client."""

from __future__ import annotations

import time
from types import TracebackType
from typing import Any

import httpx

from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import GraphQLClientError
from qai_framework.core.models import GraphQLRequest, GraphQLResponse


class GraphQLClient:
    """
    Sends GraphQL operations as JSON POST requests.

    Transport failures always raise :class:`GraphQLClientError`. GraphQL-level
    ``errors`` are returned on the response (``has_errors``) unless
    ``raise_on_errors=True``, because tests often need to assert on them.
    """

    def __init__(
        self,
        endpoint: str,
        headers: dict[str, str] | None = None,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        raise_on_errors: bool = False,
    ) -> None:
        self._endpoint = endpoint
        self._raise_on_errors = raise_on_errors
        settings = settings or get_settings()
        self._client = httpx.AsyncClient(
            headers={"Accept": "application/json", **(headers or {})},
            timeout=settings.default_timeout,
            transport=transport,
        )

    async def execute(self, request: GraphQLRequest) -> GraphQLResponse:
        payload: dict[str, Any] = {"query": request.query}
        if request.variables:
            payload["variables"] = request.variables
        if request.operation_name:
            payload["operationName"] = request.operation_name

        start = time.monotonic()
        try:
            raw = await self._client.post(self._endpoint, json=payload)
        except httpx.TimeoutException as exc:
            raise GraphQLClientError(f"GraphQL request timed out: {self._endpoint}") from exc
        except httpx.HTTPError as exc:
            raise GraphQLClientError(f"GraphQL transport error: {exc}") from exc
        elapsed_ms = (time.monotonic() - start) * 1000

        try:
            data = raw.json()
        except ValueError as exc:
            raise GraphQLClientError(
                f"Non-JSON GraphQL response (HTTP {raw.status_code}): {raw.text[:200]}"
            ) from exc
        if not isinstance(data, dict):
            raise GraphQLClientError(f"GraphQL response is not a JSON object: {raw.text[:200]}")
        if raw.status_code >= 400 and "errors" not in data:
            raise GraphQLClientError(f"GraphQL HTTP error {raw.status_code}: {raw.text[:200]}")

        response = GraphQLResponse(
            data=data.get("data"),
            errors=data.get("errors"),
            extensions=data.get("extensions"),
            elapsed_ms=elapsed_ms,
        )
        if self._raise_on_errors and response.has_errors:
            messages = "; ".join(str(e.get("message", e)) for e in response.errors or [])
            raise GraphQLClientError(f"GraphQL errors: {messages}", errors=response.errors)
        return response

    async def query(
        self,
        query: str,
        variables: dict[str, Any] | None = None,
        operation_name: str | None = None,
    ) -> GraphQLResponse:
        return await self.execute(
            GraphQLRequest(query=query, variables=variables or {}, operation_name=operation_name)
        )

    async def mutate(
        self,
        mutation: str,
        variables: dict[str, Any] | None = None,
        operation_name: str | None = None,
    ) -> GraphQLResponse:
        return await self.query(mutation, variables, operation_name)

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> GraphQLClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()
