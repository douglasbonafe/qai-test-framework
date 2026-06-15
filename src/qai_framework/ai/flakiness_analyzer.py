"""AI-powered flakiness analyzer for test run history."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from qai_framework.ai.base_provider import AIProvider
from qai_framework.ai.provider_factory import AIProviderFactory
from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import FlakinessAnalysisError
from qai_framework.core.models import (
    FlakinessAnalysisResult,
    FlakinessVerdict,
    TestOutcome,
    TestRunRecord,
)

_SYSTEM_PROMPT = """\
You are an expert software quality engineer specializing in test reliability analysis.
Your task is to analyze test execution history and determine whether a test is flaky.

A test is considered:
- STABLE: consistently passes or consistently fails (not flaky)
- FLAKY: passes and fails intermittently without code changes
- INTERMITTENT: fails occasionally due to known external factors (network, timing)
- ENVIRONMENT_DEPENDENT: results differ across environments

Respond ONLY with a JSON object matching this schema:
{
  "verdict": "stable|flaky|intermittent|environment_dependent|unknown",
  "confidence": 0.0-1.0,
  "reasoning": "concise explanation",
  "patterns_detected": ["list", "of", "patterns"],
  "recommendations": ["list", "of", "actionable", "recommendations"]
}
"""


class FlakinessAnalyzer:
    """
    Analyzes test run history with AI to detect flakiness.

    Responsibilities (SRP):
    - Load/persist run history from disk
    - Format run data for AI consumption
    - Parse AI response into typed models
    - Expose analysis results

    Does NOT run tests or interact with pytest directly.
    """

    def __init__(
        self,
        provider: AIProvider | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._provider = provider or AIProviderFactory.create(self._settings)
        self._history_path = Path(self._settings.flakiness_history_file)

    # ------------------------------------------------------------------
    # History persistence
    # ------------------------------------------------------------------

    def load_history(self) -> dict[str, list[TestRunRecord]]:
        """Load run history from JSON file, keyed by test name."""
        if not self._history_path.exists():
            return {}
        raw: dict[str, list[dict[str, Any]]] = json.loads(self._history_path.read_text())
        return {
            name: [TestRunRecord(**r) for r in records]
            for name, records in raw.items()
        }

    def save_history(self, history: dict[str, list[TestRunRecord]]) -> None:
        """Persist run history to JSON file."""
        serializable = {
            name: [r.model_dump(mode="json") for r in records]
            for name, records in history.items()
        }
        self._history_path.write_text(json.dumps(serializable, indent=2, default=str))

    def record_run(self, record: TestRunRecord) -> None:
        """Append a single run record to the history file."""
        history = self.load_history()
        if record.test_name not in history:
            history[record.test_name] = []
        history[record.test_name].append(record)
        self.save_history(history)

    # ------------------------------------------------------------------
    # AI analysis
    # ------------------------------------------------------------------

    async def analyze(self, test_name: str) -> FlakinessAnalysisResult:
        """
        Run AI flakiness analysis on a specific test's history.

        Args:
            test_name: The test identifier to analyze.

        Returns:
            FlakinessAnalysisResult with AI verdict and recommendations.

        Raises:
            FlakinessAnalysisError: If not enough runs or AI call fails.
        """
        history = self.load_history()
        records = history.get(test_name, [])

        if len(records) < self._settings.flakiness_min_runs:
            raise FlakinessAnalysisError(
                f"Test '{test_name}' has {len(records)} runs; "
                f"minimum {self._settings.flakiness_min_runs} required for analysis."
            )

        pass_count = sum(1 for r in records if r.outcome == TestOutcome.PASSED)
        fail_count = sum(1 for r in records if r.outcome == TestOutcome.FAILED)
        error_count = sum(1 for r in records if r.outcome == TestOutcome.ERROR)

        user_prompt = self._build_prompt(
            test_name=test_name,
            records=records,
            pass_count=pass_count,
            fail_count=fail_count,
            error_count=error_count,
        )

        raw_response = await self._provider.complete(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )

        parsed = self._parse_response(raw_response)

        return FlakinessAnalysisResult(
            test_name=test_name,
            verdict=FlakinessVerdict(parsed["verdict"]),
            confidence=float(parsed["confidence"]),
            reasoning=parsed["reasoning"],
            patterns_detected=parsed.get("patterns_detected", []),
            recommendations=parsed.get("recommendations", []),
            run_count=len(records),
            pass_count=pass_count,
            fail_count=fail_count,
        )

    async def analyze_all(self) -> list[FlakinessAnalysisResult]:
        """Analyze all tests in history that meet minimum run threshold."""
        history = self.load_history()
        results: list[FlakinessAnalysisResult] = []
        for test_name, records in history.items():
            if len(records) >= self._settings.flakiness_min_runs:
                result = await self.analyze(test_name)
                results.append(result)
        return results

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _build_prompt(
        self,
        test_name: str,
        records: list[TestRunRecord],
        pass_count: int,
        fail_count: int,
        error_count: int,
    ) -> str:
        """Build the user prompt from run history."""
        run_summary = "\n".join(
            f"  [{i + 1}] outcome={r.outcome.value} "
            f"duration_ms={r.duration_ms:.1f} "
            f"error={r.error_message or 'none'} "
            f"ts={r.timestamp.isoformat()}"
            for i, r in enumerate(records[-50:])  # cap at last 50 runs
        )

        return (
            f"Test: {test_name}\n"
            f"Total runs: {len(records)}\n"
            f"Passed: {pass_count} | Failed: {fail_count} | Errors: {error_count}\n"
            f"Pass rate: {pass_count / len(records):.1%}\n\n"
            f"Run history (most recent up to 50 runs):\n{run_summary}\n\n"
            "Analyze this test's flakiness and respond with the JSON schema described."
        )

    @staticmethod
    def _parse_response(raw: str) -> dict[str, Any]:
        """Extract JSON from the AI response string."""
        # Strip markdown code fences if present
        cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise FlakinessAnalysisError(
                f"AI returned non-JSON response: {raw[:200]}"
            ) from exc
