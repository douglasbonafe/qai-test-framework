from __future__ import annotations

import pytest

from qai_framework.analysis.history import HistoryStore
from qai_framework.core.models import TestOutcome

from .conftest import runs

SUITE = """
import pytest

def test_ok():
    assert 1 + 1 == 2

def test_bad_total():
    assert 40 == 25, "refund balance mismatch"

def test_gateway():
    raise ConnectionResetError("connection reset by peer")

@pytest.fixture
def db():
    raise RuntimeError("db down")

def test_needs_db(db):
    pass

@pytest.mark.skip(reason="EU tax rules pending")
def test_skipped():
    pass
"""


def test_track_records_each_outcome_with_commit_and_environment(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QAI_COMMIT", "abcdef1234567890")
    monkeypatch.setenv("QAI_ENVIRONMENT", "staging")
    pytester.makepyfile(test_orders=SUITE)

    result = pytester.runpytest("-p", "no:asyncio", "--qai-track", "--qai-history", "history.json")

    result.assert_outcomes(passed=1, failed=2, errors=1, skipped=1)
    history = HistoryStore(pytester.path / "history.json").load()
    outcomes = {name.split("::")[1]: [r.outcome for r in rs] for name, rs in history.items()}
    assert outcomes == {
        "test_ok": [TestOutcome.PASSED],
        "test_bad_total": [TestOutcome.FAILED],
        "test_gateway": [TestOutcome.ERROR],
        "test_needs_db": [TestOutcome.ERROR],
        "test_skipped": [TestOutcome.SKIPPED],
    }
    bad = history["test_orders.py::test_bad_total"][0]
    assert bad.error_message is not None
    assert bad.error_message.startswith("AssertionError: refund balance mismatch")
    assert (bad.commit, bad.environment) == ("abcdef123456", "staging")
    assert history["test_orders.py::test_gateway"][0].error_message == (
        "ConnectionResetError: connection reset by peer"
    )
    assert history["test_orders.py::test_ok"][0].error_message is None


def test_nothing_is_written_without_track(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(test_orders=SUITE)
    pytester.runpytest("-p", "no:asyncio", "--qai-history", "history.json")

    assert not (pytester.path / "history.json").exists()


def test_repeated_runs_build_a_history_that_is_classified(pytester: pytest.Pytester) -> None:
    # Fails on every third run, like a test with a hidden ordering dependency.
    pytester.makepyfile(
        test_refund="""
        from pathlib import Path

        def test_refund():
            counter = Path("count.txt")
            n = int(counter.read_text()) if counter.exists() else 0
            counter.write_text(str(n + 1))
            assert n % 3 != 2, "refund still pending"
    """
    )
    for _ in range(5):
        pytester.runpytest("-p", "no:asyncio", "--qai-track", "--qai-history", "history.json")

    result = pytester.runpytest(
        "-p", "no:asyncio", "--qai-track", "--qai-history", "history.json", "--qai-flakiness"
    )

    result.stdout.fnmatch_lines(
        [
            "*qai flakiness*",
            "flaky * 4/6 * test_refund.py::test_refund: Passed 4 of 6 runs*",
            "1 tests: 1 flaky; 1 need investigation",
        ]
    )


def test_flakiness_summary_reads_existing_history(pytester: pytest.Pytester) -> None:
    HistoryStore(pytester.path / "h.json").append(runs("FFFFF", name="test_x.py::test_coupon"))
    pytester.makepyfile(test_x="def test_coupon():\n    pass\n")

    result = pytester.runpytest("-p", "no:asyncio", "--qai-history", "h.json", "--qai-flakiness")

    result.stdout.fnmatch_lines(["broken * 0/5 * test_x.py::test_coupon: Failed all 5 runs*"])


def test_flakiness_summary_without_history_says_so(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(test_x="def test_a():\n    pass\n")
    result = pytester.runpytest("-p", "no:asyncio", "--qai-history", "none.json", "--qai-flakiness")

    result.stdout.fnmatch_lines(["No run history in none.json; run with --qai-track first."])
