"""Async HTTP client with retry rules that are safe for non-idempotent requests."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Any

import httpx

from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import APIClientError
from qai_framework.core.models import APIRequestConfig, APIResponse, HTTPMethod

#: Gateway errors that usually clear on their own.
RETRYABLE_STATUS = frozenset({502, 503, 504})

Sleep = Callable[[float], Awaitable[None]]


class HTTPAPIClient:
    """
    Async HTTP client built on httpx.

    Retry policy (``settings.default_retries`` retries, exponential backoff from
    ``settings.default_retry_delay``):

    * Connection errors are retried for every method: the request never reached the server.
    * Timeouts and 502/503/504 responses are retried only for idempotent methods
      (GET, PUT, DELETE). Retrying a POST that timed out could create a second order.
    * Other status codes are returned to the caller as-is; asserting on them is the test's job.

    ``transport`` lets tests and demos run against an in-process fake (``httpx.MockTransport``).
    """

    def __init__(
        self,
        base_url: str = "",
        default_headers: dict[str, str] | None = None,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._settings = settings or get_settings()
        self._sleep = sleep
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=default_headers or {},
            timeout=self._settings.default_timeout,
            follow_redirects=True,
            transport=transport,
        )

    @property
    def max_attempts(self) -> int:
        return self._settings.default_retries + 1

    async def request(self, config: APIRequestConfig) -> APIResponse:
        """Send the request, retrying per the policy above."""
        last_attempt = self.max_attempts
        for attempt in range(1, last_attempt + 1):
            start = time.monotonic()
            try:
                response = await self._client.request(
                    method=config.method.value,
                    url=config.url,
                    headers=config.headers,
                    params=config.params,
                    json=config.json_body,
                    timeout=config.timeout
                    if config.timeout is not None
                    else httpx.USE_CLIENT_DEFAULT,
                )
            except httpx.ConnectError as exc:
                if attempt == last_attempt:
                    raise APIClientError(
                        f"Connection failed after {attempt} attempt(s): {config.url}", attempt
                    ) from exc
            except httpx.TimeoutException as exc:
                if not config.method.is_idempotent or attempt == last_attempt:
                    raise APIClientError(
                        f"Request timed out after {attempt} attempt(s): "
                        f"{config.method.value} {config.url}",
                        attempt,
                    ) from exc
            except httpx.HTTPError as exc:
                raise APIClientError(f"HTTP error: {exc}", attempt) from exc
            else:
                retryable = response.status_code in RETRYABLE_STATUS and config.method.is_idempotent
                if not retryable or attempt == last_attempt:
                    return self._capture(response, start, attempt)

            await self._sleep(self._settings.default_retry_delay * 2 ** (attempt - 1))

        raise AssertionError("unreachable")  # pragma: no cover

    @staticmethod
    def _capture(response: httpx.Response, start: float, attempts: int) -> APIResponse:
        body: Any
        try:
            body = response.json()
        except ValueError:
            body = response.text
        return APIResponse(
            status_code=response.status_code,
            headers=dict(response.headers),
            body=body,
            elapsed_ms=(time.monotonic() - start) * 1000,
            attempts=attempts,
        )

    async def get(self, url: str, **kwargs: Any) -> APIResponse:
        return await self.request(APIRequestConfig(url=url, method=HTTPMethod.GET, **kwargs))

    async def post(self, url: str, json: Any = None, **kwargs: Any) -> APIResponse:
        return await self.request(
            APIRequestConfig(url=url, method=HTTPMethod.POST, json=json, **kwargs)
        )

    async def put(self, url: str, json: Any = None, **kwargs: Any) -> APIResponse:
        return await self.request(
            APIRequestConfig(url=url, method=HTTPMethod.PUT, json=json, **kwargs)
        )

    async def patch(self, url: str, json: Any = None, **kwargs: Any) -> APIResponse:
        return await self.request(
            APIRequestConfig(url=url, method=HTTPMethod.PATCH, json=json, **kwargs)
        )

    async def delete(self, url: str, **kwargs: Any) -> APIResponse:
        return await self.request(APIRequestConfig(url=url, method=HTTPMethod.DELETE, **kwargs))

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> HTTPAPIClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()
