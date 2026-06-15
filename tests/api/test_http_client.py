"""Tests for the HTTPAPIClient against httpbin.org."""

from __future__ import annotations

import pytest

from qai_framework.api.client import HTTPAPIClient
from qai_framework.core.models import HTTPMethod


@pytest.mark.api
@pytest.mark.asyncio
async def test_get_returns_200(httpbin_client: HTTPAPIClient, assert_status) -> None:
    """GET /get should return HTTP 200."""
    response = await httpbin_client.get("/get")
    assert_status(response, 200)


@pytest.mark.api
@pytest.mark.asyncio
async def test_get_response_contains_url(httpbin_client: HTTPAPIClient) -> None:
    """Response body should include the request URL."""
    response = await httpbin_client.get("/get")
    assert "url" in response.body


@pytest.mark.api
@pytest.mark.asyncio
async def test_post_sends_json_body(httpbin_client: HTTPAPIClient, assert_status) -> None:
    """POST /post with JSON body should echo it back."""
    payload = {"name": "qai", "version": "0.1.0"}
    response = await httpbin_client.post("/post", json=payload)
    assert_status(response, 200)
    assert response.body["json"] == payload


@pytest.mark.api
@pytest.mark.asyncio
async def test_custom_headers_forwarded(httpbin_client: HTTPAPIClient) -> None:
    """Custom headers should be reflected in httpbin response."""
    response = await httpbin_client.get(
        "/headers",
        headers={"X-Custom-Header": "qai-test"},
    )
    headers = {k.lower(): v for k, v in response.body["headers"].items()}
    assert headers.get("x-custom-header") == "qai-test"


@pytest.mark.api
@pytest.mark.asyncio
async def test_query_params_sent(httpbin_client: HTTPAPIClient) -> None:
    """Query parameters should reach the server."""
    response = await httpbin_client.get("/get", params={"foo": "bar", "num": "42"})
    assert response.body["args"] == {"foo": "bar", "num": "42"}


@pytest.mark.api
@pytest.mark.asyncio
async def test_404_returns_status(httpbin_client: HTTPAPIClient, assert_status) -> None:
    """Non-existent path should return 404."""
    response = await httpbin_client.get("/status/404")
    assert_status(response, 404)


@pytest.mark.api
@pytest.mark.asyncio
async def test_delete_returns_200(httpbin_client: HTTPAPIClient, assert_status) -> None:
    """DELETE /delete should return HTTP 200."""
    response = await httpbin_client.delete("/delete")
    assert_status(response, 200)


@pytest.mark.api
@pytest.mark.asyncio
async def test_response_elapsed_ms_positive(httpbin_client: HTTPAPIClient) -> None:
    """Response elapsed_ms should be a positive float."""
    response = await httpbin_client.get("/get")
    assert response.elapsed_ms > 0


@pytest.mark.api
@pytest.mark.asyncio
async def test_context_manager_closes_client() -> None:
    """Client used as async context manager should close cleanly."""
    async with HTTPAPIClient(base_url="https://httpbin.org") as client:
        response = await client.get("/get")
        assert response.status_code == 200
    # After __aexit__ the internal client should be None
    assert client._client is None
