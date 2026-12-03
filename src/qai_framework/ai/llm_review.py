"""Second opinion from an LLM on tests the heuristic flagged."""

from __future__ import annotations

from collections.abc import Sequence

from qai_framework.ai.base_provider import AIProvider, parse_json_object
from qai_framework.core.exceptions import AIProviderError
from qai_framework.core.models import FlakinessAnalysisResult, FlakinessVerdict, TestRunRecord

SYSTEM_PROMPT = """\
You review automated-test run histories for a QA team and classify each test.
Verdicts: stable (always passes), broken (fails consistently or since a specific change),
flaky (passes and fails without a code change), intermittent (failures caused by transient
infrastructure errors), environment_dependent (outcome depends on the environment).
A deterministic classifier has already given a verdict; confirm it or correct it.
Answer with one JSON object and nothing else:
{"verdict": "...", "confidence": 0.0-1.0, "reasoning": "...",
 "patterns_detected": ["..."], "recommendations": ["..."]}
"""

#: Verdicts the heuristic is certain about; sending them to a model adds cost, not information.
SKIP_REVIEW = {FlakinessVerdict.STABLE, FlakinessVerdict.INSUFFICIENT_DATA}
MAX_RUNS_IN_PROMPT = 50


class LLMFlakinessReviewer:
    """Asks a model to confirm or correct heuristic verdicts."""

    def __init__(self, provider: AIProvider) -> None:
        self._provider = provider

    async def review(
        self, heuristic: FlakinessAnalysisResult, runs: Sequence[TestRunRecord]
    ) -> FlakinessAnalysisResult:
        if heuristic.verdict in SKIP_REVIEW:
            return heuristic
        answer = parse_json_object(
            await self._provider.complete(SYSTEM_PROMPT, build_prompt(heuristic, runs))
        )
        try:
            verdict = FlakinessVerdict(answer["verdict"])
            confidence = float(answer["confidence"])
            reasoning = str(answer["reasoning"])
        except (KeyError, ValueError, TypeError) as exc:
            raise AIProviderError(f"Unusable review for {heuristic.test_name}: {answer}") from exc
        if verdict is FlakinessVerdict.INSUFFICIENT_DATA or not 0.0 <= confidence <= 1.0:
            raise AIProviderError(f"Unusable review for {heuristic.test_name}: {answer}")
        # Counts and the investigation flag come from the recorded history, never from the model.
        return heuristic.model_copy(
            update={
                "verdict": verdict,
                "confidence": confidence,
                "reasoning": reasoning,
                "patterns_detected": [str(p) for p in answer.get("patterns_detected", [])],
                "recommendations": [str(r) for r in answer.get("recommendations", [])],
                "source": "llm",
            }
        )


def build_prompt(heuristic: FlakinessAnalysisResult, runs: Sequence[TestRunRecord]) -> str:
    recent = sorted(runs, key=lambda r: r.timestamp)[-MAX_RUNS_IN_PROMPT:]
    lines = [
        f"{r.timestamp.isoformat()} {r.outcome.value} {r.duration_ms:.0f}ms"
        f" commit={r.commit or '-'} env={r.environment or '-'}"
        f" error={(r.error_message or '-')[:200]}"
        for r in recent
    ]
    return (
        f"Test: {heuristic.test_name}\n"
        f"Runs: {heuristic.run_count}, passed {heuristic.pass_count}, "
        f"failed {heuristic.fail_count}\n"
        f"Heuristic verdict: {heuristic.verdict.value} ({heuristic.reasoning})\n"
        f"Most recent {len(lines)} runs, oldest first:\n" + "\n".join(lines)
    )
