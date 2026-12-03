from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from qai_framework.api.client import HTTPAPIClient
from qai_framework.core.config import Settings
from qai_framework.core.exceptions import APIClientError

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    """Transport that answers from a script of responses/exceptions and records requests."""

    def __init__(self, *script: httpx.Response | Exception) -> None:
        self.script = list(script)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def client(
    settings: Settings, transport: Recorder, sleeps: list[float] | None = None
) -> HTTPAPIClient:
    async def fake_sleep(seconds: float) -> None:
        if sleeps is not None:
            sleeps.append(seconds)

    return HTTPAPIClient(
        "https://orders.test/api/",
        default_headers={"Authorization": "Bearer t"},
        settings=settings,
        transport=httpx.MockTransport(transport),
        sleep=fake_sleep,
    )


async def test_sends_method_path_query_headers_and_json(settings: Settings) -> None:
    rec = Recorder(httpx.Response(201, json={"id": "ord_1"}, headers={"X-Request-Id": "r1"}))
    async with client(settings, rec) as api:
        resp = await api.post(
            "/orders",
            json={"lines": [{"sku": "MUG", "quantity": 2}]},
            params={"dry_run": "1"},
            headers={"Idempotency-Key": "k1"},
        )

    sent = rec.requests[0]
    assert (sent.method, str(sent.url)) == ("POST", "https://orders.test/api/orders?dry_run=1")
    assert sent.headers["authorization"] == "Bearer t"
    assert sent.headers["idempotency-key"] == "k1"
    assert json.loads(sent.content) == {"lines": [{"sku": "MUG", "quantity": 2}]}
    assert (resp.status_code, resp.body, resp.attempts) == (201, {"id": "ord_1"}, 1)
    assert resp.headers["x-request-id"] == "r1"


async def test_non_json_body_is_returned_as_text(settings: Settings) -> None:
    async with client(settings, Recorder(httpx.Response(200, text="OK"))) as api:
        assert (await api.get("/health")).body == "OK"


async def test_get_is_retried_on_503_with_exponential_backoff(settings: Settings) -> None:
    settings = settings.model_copy(update={"default_retry_delay": 0.5, "default_retries": 3})
    rec = Recorder(*[httpx.Response(503)] * 3, httpx.Response(200, json=[]))
    sleeps: list[float] = []
    async with client(settings, rec, sleeps) as api:
        resp = await api.get("/orders")

    assert (resp.status_code, resp.attempts) == (200, 4)
    assert sleeps == [0.5, 1.0, 2.0]


async def test_last_retryable_response_is_returned_when_retries_run_out(settings: Settings) -> None:
    rec = Recorder(httpx.Response(503), httpx.Response(502), httpx.Response(504))
    async with client(settings, rec) as api:
        resp = await api.get("/orders")

    assert (resp.status_code, resp.attempts) == (504, 3)
    assert rec.script == []


async def test_post_is_not_retried_on_503(settings: Settings) -> None:
    rec = Recorder(httpx.Response(503), httpx.Response(201))
    async with client(settings, rec) as api:
        resp = await api.post("/orders", json={})

    assert (resp.status_code, resp.attempts, len(rec.requests)) == (503, 1, 1)


async def test_client_errors_are_not_retried(settings: Settings) -> None:
    rec = Recorder(httpx.Response(404), httpx.Response(200))
    async with client(settings, rec) as api:
        assert (await api.get("/orders/x")).status_code == 404
    assert len(rec.requests) == 1


async def test_post_timeout_is_not_retried(settings: Settings) -> None:
    rec = Recorder(httpx.ReadTimeout("slow"), httpx.Response(201))
    async with client(settings, rec) as api:
        with pytest.raises(APIClientError, match="timed out after 1 attempt") as exc:
            await api.post("/orders", json={})
    assert exc.value.attempts == 1


async def test_get_timeout_is_retried(settings: Settings) -> None:
    rec = Recorder(httpx.ReadTimeout("slow"), httpx.Response(200, json={"ok": True}))
    async with client(settings, rec) as api:
        assert (await api.get("/orders")).attempts == 2


async def test_connection_errors_are_retried_even_for_post(settings: Settings) -> None:
    rec = Recorder(httpx.ConnectError("refused"), httpx.Response(201))
    async with client(settings, rec) as api:
        resp = await api.post("/orders", json={})
    assert (resp.status_code, resp.attempts) == (201, 2)


async def test_connection_errors_give_up_after_max_attempts(settings: Settings) -> None:
    rec = Recorder(*[httpx.ConnectError("refused")] * 3)
    async with client(settings, rec) as api:
        with pytest.raises(APIClientError, match="after 3 attempt") as exc:
            await api.get("/orders")
    assert exc.value.attempts == 3


async def test_zero_retries_means_one_attempt(settings: Settings) -> None:
    settings = settings.model_copy(update={"default_retries": 0})
    rec = Recorder(httpx.Response(503), httpx.Response(200))
    async with client(settings, rec) as api:
        assert (await api.get("/orders")).status_code == 503
