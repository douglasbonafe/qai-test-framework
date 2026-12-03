from __future__ import annotations

import random

import pytest

from qai_framework.analysis.classifier import ClassifierConfig, classify, classify_history
from qai_framework.core.models import FlakinessVerdict as V

from .conftest import runs


def test_needs_min_runs_and_ignores_skips_when_counting() -> None:
    result = classify("t", runs("PPSSPP"), ClassifierConfig(min_runs=5))

    assert result.verdict is V.INSUFFICIENT_DATA
    assert result.run_count == 4
    assert result.confidence == 0.0
    assert result.needs_investigation is False


def test_exactly_min_runs_gets_a_verdict() -> None:
    assert classify("t", runs("PPPPP"), ClassifierConfig(min_runs=5)).verdict is V.STABLE


def test_all_passing_is_stable_with_confidence_growing_with_runs() -> None:
    five = classify("t", runs("P" * 5))
    twenty = classify("t", runs("P" * 20))

    assert (five.verdict, twenty.verdict) == (V.STABLE, V.STABLE)
    assert five.confidence == pytest.approx(0.61)  # 0.5 + 0.45 * 5/20
    assert twenty.confidence == pytest.approx(0.95)
    assert five.recommendations == []


def test_never_passing_is_broken_not_flaky() -> None:
    result = classify("t", runs("FFEFF"))

    assert result.verdict is V.BROKEN
    assert (result.pass_count, result.fail_count) == (0, 5)
    assert result.needs_investigation is True


def test_failing_since_a_commit_is_a_regression() -> None:
    commits = ["a1", "a1", "b2", "b2", "c3", "c3", "c3"]
    result = classify("t", runs("PPPPFFF", commits=commits))

    assert result.verdict is V.BROKEN
    assert "commit c3" in result.reasoning
    assert result.patterns_detected == ["regression since c3"]


def test_a_single_trailing_failure_is_not_called_a_regression() -> None:
    assert classify("t", runs("PPPPPF")).verdict is V.FLAKY


def test_history_is_ordered_by_timestamp_not_file_order() -> None:
    history = runs("PPPPFFF")
    random.Random(7).shuffle(history)

    assert classify("t", history).verdict is V.BROKEN


def test_pass_and_fail_mixed_with_assertion_errors_is_flaky() -> None:
    result = classify("t", runs("PPFPPFPP"))

    assert result.verdict is V.FLAKY
    assert "outcome changed 4 time(s) across 8 runs" in result.patterns_detected
    assert result.pass_rate == pytest.approx(0.75)
    assert result.needs_investigation is True  # 0.75 < default threshold 0.8


def test_same_commit_evidence_raises_flaky_confidence() -> None:
    plain = classify("t", runs("PPFPPFPP"))
    same = classify("t", runs("PPFPPFPP", commits=["x1"] * 8))

    assert same.confidence == pytest.approx(plain.confidence + 0.1)
    assert "passed and failed on the same commit: x1" in same.patterns_detected
    assert same.reasoning.endswith("including on the same commit.")


def test_threshold_boundary_is_strict() -> None:
    at = classify("t", runs("PPPPFPPPPF"), ClassifierConfig(threshold=0.8))  # 0.8
    below = classify("t", runs("PPPPFPPPPF"), ClassifierConfig(threshold=0.81))

    assert at.needs_investigation is False
    assert below.needs_investigation is True


@pytest.mark.parametrize(
    "error",
    [
        "ReadTimeout: timed out",
        "ConnectError: connection reset by peer",
        "AssertionError: assert 503 == 200",
        "HTTPStatusError: 429 Too Many Requests",
    ],
)
def test_only_transient_errors_is_intermittent(error: str) -> None:
    assert classify("t", runs("PPFPPFPP", error=error)).verdict is V.INTERMITTENT


def test_one_real_assertion_among_transient_errors_is_flaky() -> None:
    history = runs("PPFPPFPP", error="ReadTimeout: timed out")
    history[5] = history[5].model_copy(update={"error_message": "AssertionError: 40 != 25"})

    assert classify("t", history).verdict is V.FLAKY


def test_status_code_inside_another_number_is_not_transient() -> None:
    assert (
        classify("t", runs("PPFPPFPP", error="AssertionError: order 15030 missing")).verdict
        is V.FLAKY
    )


def test_environment_split_is_environment_dependent() -> None:
    envs = ["ci", "staging"] * 4
    result = classify("t", runs("PFPFPFPF", envs=envs))

    assert result.verdict is V.ENVIRONMENT_DEPENDENT
    assert result.patterns_detected[0] == "fails only in staging"


def test_environment_with_mixed_outcomes_is_not_an_environment_split() -> None:
    envs = ["ci", "staging"] * 4
    assert classify("t", runs("PFPFPPPF", envs=envs)).verdict is V.FLAKY


def test_untagged_runs_prevent_an_environment_verdict() -> None:
    envs = ["ci", "staging"] * 4
    history = runs("PFPFPFPF", envs=envs)
    history[0] = history[0].model_copy(update={"environment": None})

    assert classify("t", history).verdict is V.FLAKY


def test_slow_failures_are_reported() -> None:
    durations = [100, 100, 3000, 100, 100, 3000, 100, 100]
    result = classify("t", runs("PPFPPFPP", durations=durations))

    assert "failed runs are 30.0x slower (median 3000 ms vs 100 ms)" in result.patterns_detected


def test_history_is_sorted_by_severity_then_name() -> None:
    history = {
        "b_stable": runs("PPPPP"),
        "a_stable": runs("PPPPP"),
        "flaky": runs("PFPFP"),
        "broken": runs("FFFFF"),
        "new": runs("PP"),
    }
    order = [r.test_name for r in classify_history(history)]

    assert order == ["broken", "flaky", "new", "a_stable", "b_stable"]
