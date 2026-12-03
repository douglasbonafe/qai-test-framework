from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from qai_framework.core.config import Settings
from qai_framework.core.models import TestOutcome, TestRunRecord

START = datetime(2026, 11, 2, 2, 0, tzinfo=UTC)
_CODES = {
    "P": TestOutcome.PASSED,
    "F": TestOutcome.FAILED,
    "E": TestOutcome.ERROR,
    "S": TestOutcome.SKIPPED,
}


def runs(
    pattern: str,
    name: str = "tests/test_orders.py::test_refund",
    error: str = "AssertionError: assert 'pending' == 'refunded'",
    commits: list[str] | None = None,
    envs: list[str] | None = None,
    durations: list[float] | None = None,
) -> list[TestRunRecord]:
    """Build a history from a pattern such as "PPFP" (P pass, F fail, E error, S skip)."""
    out = []
    for i, code in enumerate(pattern):
        outcome = _CODES[code]
        out.append(
            TestRunRecord(
                test_name=name,
                outcome=outcome,
                duration_ms=durations[i] if durations else 100.0,
                error_message=error if outcome in (TestOutcome.FAILED, TestOutcome.ERROR) else None,
                timestamp=START + timedelta(hours=i),
                commit=commits[i] if commits else None,
                environment=envs[i] if envs else None,
            )
        )
    return out


@pytest.fixture
def settings() -> Settings:
    """Settings that ignore any .env file and do not sleep between retries."""
    return Settings(_env_file=None, default_retries=2, default_retry_delay=0.0)  # type: ignore[call-arg]
