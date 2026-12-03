"""
pytest plugin (registered through the ``pytest11`` entry point).

``--qai-track``      record every test outcome into the run history
``--qai-history P``  history file (default: ``QAI_FLAKINESS_HISTORY_FILE`` or .qai_run_history.json)
``--qai-flakiness``  print the flakiness verdicts for the whole history after the run

Each record is tagged with the commit (``QAI_COMMIT``, else ``GITHUB_SHA``) and the
environment (``QAI_ENVIRONMENT``) when those variables are set; the classifier uses both.
"""

from __future__ import annotations

import os
from collections.abc import Generator

import pytest

from qai_framework.analysis.classifier import ClassifierConfig, classify_history
from qai_framework.analysis.history import HistoryStore
from qai_framework.analysis.report import plain_lines
from qai_framework.core.config import Settings
from qai_framework.core.models import TestOutcome, TestRunRecord

_RECORDS = pytest.StashKey[list[TestRunRecord]]()
MAX_ERROR_CHARS = 500


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("qai", "qai-test-framework")
    group.addoption("--qai-track", action="store_true", help="Record test outcomes to the history.")
    group.addoption("--qai-history", metavar="PATH", default=None, help="Run-history file.")
    group.addoption(
        "--qai-flakiness", action="store_true", help="Print flakiness verdicts after the run."
    )


def pytest_configure(config: pytest.Config) -> None:
    config.stash[_RECORDS] = []


def _history(config: pytest.Config) -> HistoryStore:
    path = config.getoption("qai_history") or Settings().flakiness_history_file
    return HistoryStore(path)


def _outcome(report: pytest.TestReport, call: pytest.CallInfo[None]) -> TestOutcome | None:
    if report.when == "setup":
        if report.skipped:
            return TestOutcome.SKIPPED
        return TestOutcome.ERROR if report.failed else None
    if report.when != "call":
        return None
    if report.passed:
        return TestOutcome.PASSED
    if report.skipped:
        return TestOutcome.SKIPPED
    if call.excinfo is not None and call.excinfo.errisinstance(AssertionError):
        return TestOutcome.FAILED
    return TestOutcome.ERROR


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if item.config.getoption("qai_track"):
        outcome = _outcome(report, call)
        if outcome is not None:
            error = None
            if outcome in (TestOutcome.FAILED, TestOutcome.ERROR) and call.excinfo is not None:
                error = f"{call.excinfo.typename}: {call.excinfo.value}"[:MAX_ERROR_CHARS]
            sha = os.environ.get("QAI_COMMIT") or os.environ.get("GITHUB_SHA")
            item.config.stash[_RECORDS].append(
                TestRunRecord(
                    test_name=item.nodeid,
                    outcome=outcome,
                    duration_ms=report.duration * 1000,
                    error_message=error,
                    commit=sha[:12] if sha else None,
                    environment=os.environ.get("QAI_ENVIRONMENT") or None,
                )
            )
    return report


def pytest_sessionfinish(session: pytest.Session) -> None:
    records = session.config.stash.get(_RECORDS, [])
    if session.config.getoption("qai_track") and records:
        _history(session.config).append(records)


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    if not config.getoption("qai_flakiness"):
        return
    store = _history(config)
    results = classify_history(store.load(), ClassifierConfig.from_settings(Settings()))
    terminalreporter.section("qai flakiness")
    if not results:
        terminalreporter.write_line(f"No run history in {store.path}; run with --qai-track first.")
        return
    for line in plain_lines(results):
        terminalreporter.write_line(line)
