"""Unit tests for custom exceptions."""

from qai_framework.core.exceptions import (
    APIClientError,
    GraphQLClientError,
    QAIFrameworkError,
)


def test_api_client_error_stores_status_code():
    exc = APIClientError("not found", status_code=404)
    assert exc.status_code == 404
    assert "not found" in str(exc)


def test_graphql_client_error_stores_errors():
    errors = [{"message": "field error"}]
    exc = GraphQLClientError("GraphQL failed", errors=errors)
    assert exc.errors == errors


def test_exception_hierarchy():
    assert issubclass(APIClientError, QAIFrameworkError)
    assert issubclass(GraphQLClientError, QAIFrameworkError)
