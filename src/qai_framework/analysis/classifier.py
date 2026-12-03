"""
Deterministic flakiness classifier.

Rules, applied in order to a test's non-skipped runs sorted by timestamp:

1. Fewer than ``min_runs`` runs                      -> insufficient_data
2. No failures                                       -> stable
3. No passes, or two or more failures in a row at the
   end with no pass since the first failure          -> broken (consistent failure / regression)
4. Every run tagged with an environment, and each
   environment either always passes or always fails  -> environment_dependent
5. Every failure is a transient infrastructure error
   (timeout, connection reset/refused, 429/502/503/504) -> intermittent
6. Anything else                                     -> flaky

Confidence grows with the number of runs (0.5 at zero runs, 0.95 from 20 runs) and gets
+0.1 for a flaky verdict backed by a pass and a failure on the same commit, which rules
out a code change as the cause. ``needs_investigation`` is ``pass_rate < threshold``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median

from qai_framework.core.config import Settings
from qai_framework.core.models import (
    FlakinessAnalysisResult,
    FlakinessVerdict,
    TestOutcome,
    TestRunRecord,
)

TRANSIENT_ERROR = re.compile(
    r"time(?:d)?\s?out|connection (?:reset|refused|aborted)|temporarily unavailable"
    r"|too many requests|\b(?:429|502|503|504)\b",
    re.IGNORECASE,
)

RECOMMENDATIONS: dict[FlakinessVerdict, list[str]] = {
    FlakinessVerdict.STABLE: [],
    FlakinessVerdict.INSUFFICIENT_DATA: ["Keep recording runs with --qai-track."],
    FlakinessVerdict.BROKEN: [
        "Treat as a real failure: bisect from the first failing commit.",
        "Do not add retries; they would hide the regression.",
    ],
    FlakinessVerdict.ENVIRONMENT_DEPENDENT: [
        "Diff configuration, data and dependency versions between the passing and failing "
        "environments.",
    ],
    FlakinessVerdict.INTERMITTENT: [
        "Check the health and timeouts of the dependency named in the errors.",
        "Retry only idempotent calls, or replace the dependency with a fake in this test.",
    ],
    FlakinessVerdict.FLAKY: [
        "Quarantine the test and look for shared state, ordering or timing assumptions.",
        "Rerun it in isolation and in random order to reproduce the failure.",
    ],
}


@dataclass(frozen=True)
class ClassifierConfig:
    min_runs: int = 5
    threshold: float = 0.8
    slowdown_ratio: float = 2.0

    @classmethod
    def from_settings(cls, settings: Settings) -> ClassifierConfig:
        return cls(min_runs=settings.flakiness_min_runs, threshold=settings.flakiness_threshold)


def _evidence(run_count: int) -> float:
    return round(min(0.95, 0.5 + 0.45 * min(run_count, 20) / 20), 2)


def _passed(run: TestRunRecord) -> bool:
    return run.outcome is TestOutcome.PASSED


def classify(
    test_name: str,
    records: Iterable[TestRunRecord],
    config: ClassifierConfig | None = None,
) -> FlakinessAnalysisResult:
    """Classify one test's history. See the module docstring for the rules."""
    cfg = config or ClassifierConfig()
    runs = sorted(
        (r for r in records if r.outcome is not TestOutcome.SKIPPED), key=lambda r: r.timestamp
    )
    passed = [r for r in runs if _passed(r)]
    failed = [r for r in runs if not _passed(r)]
    n, p, f = len(runs), len(passed), len(failed)

    def result(
        verdict: FlakinessVerdict,
        reasoning: str,
        patterns: list[str] | None = None,
        confidence: float | None = None,
    ) -> FlakinessAnalysisResult:
        insufficient = verdict is FlakinessVerdict.INSUFFICIENT_DATA
        return FlakinessAnalysisResult(
            test_name=test_name,
            verdict=verdict,
            confidence=0.0 if insufficient else (confidence or _evidence(n)),
            reasoning=reasoning,
            patterns_detected=patterns or [],
            recommendations=list(RECOMMENDATIONS[verdict]),
            run_count=n,
            pass_count=p,
            fail_count=f,
            needs_investigation=not insufficient and p / n < cfg.threshold,
        )

    if n < cfg.min_runs:
        return result(
            FlakinessVerdict.INSUFFICIENT_DATA,
            f"{n} run(s) recorded; at least {cfg.min_runs} are needed for a verdict.",
        )
    if f == 0:
        return result(FlakinessVerdict.STABLE, f"Passed all {n} runs.")
    if p == 0:
        return result(
            FlakinessVerdict.BROKEN,
            f"Failed all {n} runs: a consistent failure, not flakiness.",
        )

    first_failure = next(i for i, r in enumerate(runs) if not _passed(r))
    tail = runs[first_failure:]
    if len(tail) >= 2 and not any(_passed(r) for r in tail):
        since = tail[0]
        where = f" at commit {since.commit}" if since.commit else ""
        return result(
            FlakinessVerdict.BROKEN,
            f"Passed {p} run(s), then failed all of the last {len(tail)} runs, starting "
            f"{since.timestamp:%Y-%m-%d}{where}: a regression, not flakiness.",
            [f"regression since {since.commit}"] if since.commit else [],
        )

    patterns: list[str] = []
    flips = sum(1 for a, b in zip(runs, runs[1:], strict=False) if _passed(a) != _passed(b))
    patterns.append(f"outcome changed {flips} time(s) across {n} runs")

    passing_ms = median(r.duration_ms for r in passed)
    failing_ms = median(r.duration_ms for r in failed)
    if passing_ms > 0 and failing_ms / passing_ms >= cfg.slowdown_ratio:
        patterns.append(
            f"failed runs are {failing_ms / passing_ms:.1f}x slower "
            f"(median {failing_ms:.0f} ms vs {passing_ms:.0f} ms)"
        )

    by_env: dict[str, list[TestRunRecord]] = defaultdict(list)
    for r in runs:
        if r.environment:
            by_env[r.environment].append(r)
    if len(by_env) >= 2 and sum(len(v) for v in by_env.values()) == n:
        always_fail = sorted(e for e, rs in by_env.items() if not any(_passed(r) for r in rs))
        always_pass = sorted(e for e, rs in by_env.items() if all(_passed(r) for r in rs))
        if always_fail and always_pass and len(always_fail) + len(always_pass) == len(by_env):
            return result(
                FlakinessVerdict.ENVIRONMENT_DEPENDENT,
                f"Fails every run in {', '.join(always_fail)} and passes every run in "
                f"{', '.join(always_pass)}.",
                [f"fails only in {', '.join(always_fail)}", *patterns],
            )

    by_commit: dict[str, set[bool]] = defaultdict(set)
    for r in runs:
        if r.commit:
            by_commit[r.commit].add(_passed(r))
    same_commit = sorted(c for c, outcomes in by_commit.items() if len(outcomes) == 2)
    if same_commit:
        patterns.append(f"passed and failed on the same commit: {', '.join(same_commit[:3])}")

    if all(r.error_message and TRANSIENT_ERROR.search(r.error_message) for r in failed):
        return result(
            FlakinessVerdict.INTERMITTENT,
            f"Failed {f} of {n} runs, every time with a transient infrastructure error "
            "(timeout, connection reset or gateway error).",
            patterns,
        )

    confidence = min(0.95, _evidence(n) + 0.1) if same_commit else _evidence(n)
    reason = f"Passed {p} of {n} runs and failed the rest with test-level errors"
    reason += ", including on the same commit." if same_commit else "."
    return result(FlakinessVerdict.FLAKY, reason, patterns, round(confidence, 2))


SEVERITY = [
    FlakinessVerdict.BROKEN,
    FlakinessVerdict.FLAKY,
    FlakinessVerdict.INTERMITTENT,
    FlakinessVerdict.ENVIRONMENT_DEPENDENT,
    FlakinessVerdict.INSUFFICIENT_DATA,
    FlakinessVerdict.STABLE,
]


def classify_history(
    history: dict[str, list[TestRunRecord]],
    config: ClassifierConfig | None = None,
) -> list[FlakinessAnalysisResult]:
    """Classify every test, most severe first, then by name."""
    results = [classify(name, runs, config) for name, runs in history.items()]
    return sorted(results, key=lambda r: (SEVERITY.index(r.verdict), r.test_name))
