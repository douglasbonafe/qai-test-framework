"""End to end: the documented demo command on the bundled order-service history."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from qai_framework.cli import main
from qai_framework.core.config import Settings

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "order_service_history.json"
PREFIX = "tests/api/test_orders.py::"


def report_json(capsys: pytest.CaptureFixture[str], settings: Settings, *extra: str) -> list[dict]:
    assert main(["report", str(EXAMPLE), "--json", *extra], settings=settings) == 0
    return json.loads(capsys.readouterr().out)


def test_demo_history_gets_the_expected_verdict_per_test(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    results = report_json(capsys, settings)

    verdicts = {r["test_name"].removeprefix(PREFIX): r["verdict"] for r in results}
    assert verdicts == {
        "test_expired_coupon_is_rejected": "broken",
        "test_partial_refund_updates_balance": "flaky",
        "test_payment_webhook_is_acknowledged": "intermittent",
        "test_inventory_reserved_on_checkout": "environment_dependent",
        "test_order_history_is_paginated": "insufficient_data",
        "test_create_order_returns_201": "stable",
        "test_tax_for_eu_customer": "stable",
    }
    # Most severe first.
    assert [r["verdict"] for r in results][:2] == ["broken", "flaky"]
    by_name = {r["test_name"].removeprefix(PREFIX): r for r in results}
    assert by_name["test_tax_for_eu_customer"]["run_count"] == 15  # 5 skipped runs excluded
    assert by_name["test_expired_coupon_is_rejected"]["patterns_detected"] == [
        "regression since c0ffee1"
    ]
    assert by_name["test_partial_refund_updates_balance"]["pass_rate"] == 0.85


def test_cli_options_override_settings(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    results = report_json(capsys, settings, "--min-runs", "2", "--threshold", "0.9")
    by_name = {r["test_name"].removeprefix(PREFIX): r for r in results}

    assert by_name["test_order_history_is_paginated"]["verdict"] == "stable"
    assert by_name["test_partial_refund_updates_balance"]["needs_investigation"] is True


def test_strict_exits_1_when_something_needs_investigation(settings: Settings) -> None:
    assert main(["report", str(EXAMPLE), "--strict"], settings=settings) == 1


def test_table_output_ends_with_a_summary(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    assert main(["report", str(EXAMPLE)], settings=settings) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert (
        "7 tests: 2 stable, 1 broken, 1 flaky, 1 intermittent, 1 environment_dependent, "
        "1 insufficient_data; 2 need investigation" in out
    )


def test_missing_history_file_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], settings: Settings, tmp_path: Path
) -> None:
    assert main(["report", str(tmp_path / "nope.json")], settings=settings) == 2
    assert "History file not found" in capsys.readouterr().err


def test_llm_review_without_api_key_fails_cleanly(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    assert main(["report", str(EXAMPLE), "--llm"], settings=settings) == 2
    assert "QAI_ANTHROPIC_API_KEY is not set" in capsys.readouterr().err
