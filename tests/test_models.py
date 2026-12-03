from __future__ import annotations

import pytest
from pydantic import ValidationError

from qai_framework.core.models import APIResponse, GraphQLResponse, HTTPMethod


def test_response_headers_are_lower_cased() -> None:
    resp = APIResponse(
        status_code=200, headers={"Content-Type": "application/json"}, body=None, elapsed_ms=1.0
    )
    assert resp.headers == {"content-type": "application/json"}


@pytest.mark.parametrize(
    ("method", "idempotent"),
    [("GET", True), ("PUT", True), ("DELETE", True), ("POST", False), ("PATCH", False)],
)
def test_idempotent_methods(method: str, idempotent: bool) -> None:
    assert HTTPMethod(method).is_idempotent is idempotent


@pytest.mark.parametrize(
    ("data", "errors", "success"),
    [({"a": 1}, None, True), ({"a": 1}, [{"message": "x"}], False), (None, None, False)],
)
def test_graphql_success_needs_data_and_no_errors(data, errors, success) -> None:  # type: ignore[no-untyped-def]
    assert GraphQLResponse(data=data, errors=errors).is_success is success


def test_settings_reject_out_of_range_threshold() -> None:
    from qai_framework.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, flakiness_threshold=1.5)  # type: ignore[call-arg]
