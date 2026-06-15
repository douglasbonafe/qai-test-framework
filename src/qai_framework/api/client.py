"""HTTP API client with retry logic and response capture."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import APIClientError
from qai_framework.core.models import APIRequestConfig, APIResponse, HTTPMethod


class BaseAPIClient(ABC):
    """Abstract base for API clients (SRP + DIP)."""

    @abstractmethod
    async def request(self, config: APIRequestConfig) -> APIResponse:
        """Execute an HTTP request and return a structured response."""
        raise NotImplementedError

    @abstractmethod
    async def close(self) -> None:
        """Release underlying resources."""
        raise NotImplementedError


class HTTPAPIClient(BaseAPIClient):
    """
    Async HTTP client built on httpx.

    Supports:
    - Configurable base URL and default headers
    - Automatic retries with exponential backoff (tenacity)
    - Response time capture
    - Structured APIResponse output

    Follows OCP: extend by subclassing and overriding _build_client().
    """

    def __init__(
        self,
        base_url: str = "",
        default_headers: dict[str, str] | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_headers = default_headers or {}
        self._settings = settings or get_settings()
        self._client: httpx.AsyncClient | None = None

    def _build_client(self) -> httpx.AsyncClient:
        """Create and return the underlying httpx client."""
        return httpx.AsyncClient(
            base_url=self._base_url,
            headers=self._default_headers,
            timeout=self._settings.default_timeout,
            follow_redirects=True,
        )

    @asynccontextmanager
    async def _get_client(self) -> AsyncIterator[httpx.AsyncClient]:
        """Yield a reusable client, creating one if needed."""
        if self._client is None:
            self._client = self._build_client()
        yield self._client

    async def request(self, config: APIRequestConfig) -> APIResponse:
        """Execute request with retry logic."""
        return await self._request_with_retry(config)

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def _request_with_retry(self, config: APIRequestConfig) -> APIResponse:
        """Internal request with tenacity retry decorator."""
        async with self._get_client() as client:
            start = time.monotonic()
            try:
                response = await client.request(
                    method=config.method.value,
                    url=config.url,
                    headers=config.headers,
                    params=config.params,
                    json=config.json_body,
                    timeout=config.timeout,
                )
            except httpx.TimeoutException as exc:
                raise APIClientError(f"Request timed out: {config.url}") from exc
            except httpx.ConnectError as exc:
                raise APIClientError(f"Connection failed: {config.url}") from exc
            except httpx.HTTPError as exc:
                raise APIClientError(f"HTTP error: {exc}") from exc

            elapsed_ms = (time.monotonic() - start) * 1000

            body: Any
            try:
                body = response.json()
            except Exception:
                body = response.text

            return APIResponse(
                status_code=response.status_code,
                headers=dict(response.headers),
                body=body,
                elapsed_ms=elapsed_ms,
            )

    async def get(self, url: str, **kwargs: Any) -> APIResponse:
        """Convenience method for GET requests."""
        return await self.request(APIRequestConfig(url=url, method=HTTPMethod.GET, **kwargs))

    async def post(self, url: str, json: dict[str, Any] | None = None, **kwargs: Any) -> APIResponse:
        """Convenience method for POST requests."""
        return await self.request(
            APIRequestConfig(url=url, method=HTTPMethod.POST, json=json, **kwargs)
        )

    async def put(self, url: str, json: dict[str, Any] | None = None, **kwargs: Any) -> APIResponse:
        """Convenience method for PUT requests."""
        return await self.request(
            APIRequestConfig(url=url, method=HTTPMethod.PUT, json=json, **kwargs)
        )

    async def patch(self, url: str, json: dict[str, Any] | None = None, **kwargs: Any) -> APIResponse:
        """Convenience method for PATCH requests."""
        return await self.request(
            APIRequestConfig(url=url, method=HTTPMethod.PATCH, json=json, **kwargs)
        )

    async def delete(self, url: str, **kwargs: Any) -> APIResponse:
        """Convenience method for DELETE requests."""
        return await self.request(APIRequestConfig(url=url, method=HTTPMethod.DELETE, **kwargs))

    async def close(self) -> None:
        """Close the underlying httpx client."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "HTTPAPIClient":
        self._client = self._build_client()
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.close()
