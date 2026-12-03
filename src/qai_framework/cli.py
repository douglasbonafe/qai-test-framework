"""Command line: ``qai report`` (flakiness verdicts) and ``qai generate`` (LLM test drafts)."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml
from rich.console import Console

from qai_framework.ai.base_provider import AIProvider
from qai_framework.analysis.classifier import ClassifierConfig, classify_history
from qai_framework.analysis.history import HistoryStore
from qai_framework.analysis.report import render_table, to_json
from qai_framework.core.config import Settings
from qai_framework.core.exceptions import QAIFrameworkError
from qai_framework.core.models import FlakinessAnalysisResult

ProviderFactory = Callable[[Settings], AIProvider]


def _default_provider(settings: Settings) -> AIProvider:
    from qai_framework.ai.anthropic_provider import AnthropicProvider

    return AnthropicProvider(settings)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qai", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    report = sub.add_parser("report", help="Classify every test in a run-history file.")
    report.add_argument("history", type=Path, help="Run-history JSON (written by --qai-track).")
    report.add_argument("--min-runs", type=int, help="Runs needed for a verdict.")
    report.add_argument("--threshold", type=float, help="Pass rate below this needs investigation.")
    report.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    report.add_argument(
        "--llm", action="store_true", help="Ask Claude to review flagged tests (needs an API key)."
    )
    report.add_argument(
        "--strict", action="store_true", help="Exit 1 when any test needs investigation."
    )

    gen = sub.add_parser("generate", help="Draft pytest cases from an endpoint spec with Claude.")
    gen.add_argument("spec", type=Path, help="YAML or JSON spec with an 'endpoints' list.")
    gen.add_argument("--out", type=Path, default=Path("generated_tests"), help="Output directory.")
    return parser


async def _report(
    args: argparse.Namespace, settings: Settings, provider_factory: ProviderFactory
) -> list[FlakinessAnalysisResult]:
    if not args.history.exists():
        raise QAIFrameworkError(f"History file not found: {args.history}")
    history = HistoryStore(args.history).load()
    config = ClassifierConfig(
        min_runs=args.min_runs or settings.flakiness_min_runs,
        threshold=args.threshold if args.threshold is not None else settings.flakiness_threshold,
    )
    results = classify_history(history, config)
    if args.llm:
        from qai_framework.ai.llm_review import LLMFlakinessReviewer

        reviewer = LLMFlakinessReviewer(provider_factory(settings))
        results = [await reviewer.review(r, history[r.test_name]) for r in results]
    return results


async def _generate(
    args: argparse.Namespace, settings: Settings, provider_factory: ProviderFactory, out: Console
) -> None:
    from qai_framework.ai.test_generator import TestCaseGenerator, write_test_file

    text = args.spec.read_text(encoding="utf-8")
    spec: Any = yaml.safe_load(text) if args.spec.suffix in {".yaml", ".yml"} else json.loads(text)
    endpoints = spec.get("endpoints") if isinstance(spec, dict) else None
    if not endpoints:
        raise QAIFrameworkError(f"{args.spec} has no 'endpoints' list")
    generator = TestCaseGenerator(provider_factory(settings), settings)
    for endpoint in endpoints:
        result = await generator.generate_from_endpoint(endpoint)
        method = str(endpoint.get("method", "GET"))
        path = write_test_file(result, args.out, method, endpoint["path"])
        out.print(
            f"{result.source_description}: {len(result.generated_cases)} test(s) -> {path}"
            + (f", {len(result.rejected_cases)} rejected" if result.rejected_cases else "")
        )
        for reason in result.rejected_cases:
            out.print(f"  rejected: {reason}")


def main(
    argv: Sequence[str] | None = None,
    provider_factory: ProviderFactory = _default_provider,
    settings: Settings | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    settings = settings or Settings()
    out = Console(highlight=False)
    err = Console(stderr=True, highlight=False)
    try:
        if args.command == "report":
            results = asyncio.run(_report(args, settings, provider_factory))
            if args.json:
                print(to_json(results))
            else:
                render_table(results, out)
            return 1 if args.strict and any(r.needs_investigation for r in results) else 0
        asyncio.run(_generate(args, settings, provider_factory, out))
        return 0
    except QAIFrameworkError as exc:
        err.print(f"error: {exc}")
        return 2
