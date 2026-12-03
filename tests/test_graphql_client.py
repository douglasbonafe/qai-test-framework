from __future__ import annotations

import json

import httpx
import pytest

from qai_framework.api.graphql_client import GraphQLClient
from qai_framework.core.config import Settings
from qai_framework.core.exceptions import GraphQLClientError

ENDPOINT = "https://orders.test/graphql"
ORDER_QUERY = "query Order($id: ID!) { order(id: $id) { id status } }"


def gql(settings: Settings, handler: httpx.MockTransport, **kwargs: bool) -> GraphQLClient:
    return GraphQLClient(
        ENDPOINT,
        headers={"Authorization": "Bearer t"},
        settings=settings,
        transport=handler,
        **kwargs,
    )


async def test_posts_query_variables_and_operation_name(settings: Settings) -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"data": {"order": {"id": "o1", "status": "PAID"}}})

    async with gql(settings, httpx.MockTransport(handler)) as client:
        resp = await client.query(ORDER_QUERY, {"id": "o1"}, operation_name="Order")

    assert sent[0].method == "POST"
    assert sent[0].headers["authorization"] == "Bearer t"
    assert json.loads(sent[0].content) == {
        "query": ORDER_QUERY,
        "variables": {"id": "o1"},
        "operationName": "Order",
    }
    assert resp.is_success
    assert resp.data == {"order": {"id": "o1", "status": "PAID"}}


async def test_empty_variables_and_name_are_omitted(settings: Settings) -> None:
    sent: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(200, json={"data": {"__typename": "Query"}})

    async with gql(settings, httpx.MockTransport(handler)) as client:
        await client.query("{ __typename }")
    assert json.loads(sent[0]) == {"query": "{ __typename }"}


async def test_graphql_errors_are_returned_by_default(settings: Settings) -> None:
    body = {"data": None, "errors": [{"message": "Order not found", "path": ["order"]}]}
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    async with gql(settings, transport) as client:
        resp = await client.query(ORDER_QUERY, {"id": "missing"})

    assert resp.has_errors
    assert not resp.is_success
    assert resp.errors == body["errors"]


async def test_graphql_errors_raise_when_requested(settings: Settings) -> None:
    body = {"errors": [{"message": "Order not found"}, {"message": "Forbidden"}]}
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    async with gql(settings, transport, raise_on_errors=True) as client:
        with pytest.raises(GraphQLClientError, match="Order not found; Forbidden") as exc:
            await client.query(ORDER_QUERY, {"id": "missing"})
    assert len(exc.value.errors) == 2


async def test_http_error_with_graphql_errors_body_is_a_response(settings: Settings) -> None:
    body = {"errors": [{"message": "Variable $id is required"}]}
    transport = httpx.MockTransport(lambda r: httpx.Response(400, json=body))
    async with gql(settings, transport) as client:
        assert (await client.query(ORDER_QUERY)).errors == body["errors"]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(502, text="<html>Bad gateway</html>"), "Non-JSON GraphQL response"),
        (httpx.Response(500, json={"detail": "boom"}), "HTTP error 500"),
        (httpx.Response(200, json=[1, 2]), "not a JSON object"),
    ],
)
async def test_unusable_responses_raise(
    settings: Settings, response: httpx.Response, message: str
) -> None:
    async with gql(settings, httpx.MockTransport(lambda r: response)) as client:
        with pytest.raises(GraphQLClientError, match=message):
            await client.query("{ __typename }")


async def test_timeout_raises_graphql_error(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with gql(settings, httpx.MockTransport(handler)) as client:
        with pytest.raises(GraphQLClientError, match="timed out"):
            await client.query("{ __typename }")
