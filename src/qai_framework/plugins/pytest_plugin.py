"""
QAI pytest plugin.

Registers hooks that:
1. Capture every test outcome into run history (for flakiness analysis)
2. Emit a post-session AI flakiness report when --qai-flakiness is passed
3. Trigger AI test generation when --qai-generate is passed
"""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from qai_framework.core.models import TestOutcome, TestRunRecord

console = Console()


# ---------------------------------------------------------------------------
# CLI options
# ---------------------------------------------------------------------------


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register QAI-specific command-line options."""
    group = parser.getgroup("qai", "QAI Framework options")
    group.addoption(
        "--qai-flakiness",
        action="store_true",
        default=False,
        help="Run AI flakiness analysis on collected run history after the session.",
    )
    group.addoption(
        "--qai-generate",
        metavar="SPEC_FILE",
        default=None,
        help="Path to a YAML/JSON spec file; generate test cases and write them to tests/ai_generated/.",
    )
    group.addoption(
        "--qai-track",
        action="store_true",
        default=False,
        help="Record test outcomes to run history (required for flakiness analysis).",
    )


# ---------------------------------------------------------------------------
# Run tracking hook
# ---------------------------------------------------------------------------


def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo) -> None:  # type: ignore[return]
    """Capture test outcome and persist to run history."""
    if call.when != "call":
        return

    if not item.config.getoption("--qai-track", default=False):
        return

    outcome: TestOutcome
    error_msg: str | None = None
    tb: str | None = None

    if call.excinfo is None:
        outcome = TestOutcome.PASSED
    elif call.excinfo.type is pytest.skip.Exception:  # type: ignore[attr-defined]
        outcome = TestOutcome.SKIPPED
    elif issubclass(call.excinfo.type, AssertionError):
        outcome = TestOutcome.FAILED
        error_msg = str(call.excinfo.value)
        tb = str(call.excinfo.traceback)
    else:
        outcome = TestOutcome.ERROR
        error_msg = str(call.excinfo.value)
        tb = str(call.excinfo.traceback)

    duration_ms = (call.duration or 0.0) * 1000

    record = TestRunRecord(
        test_id=str(uuid.uuid4()),
        test_name=item.nodeid,
        outcome=outcome,
        duration_ms=duration_ms,
        error_message=error_msg,
        traceback=tb,
    )

    # Lazy import to avoid heavy deps at collection time
    from qai_framework.ai.flakiness_analyzer import FlakinessAnalyzer

    analyzer = FlakinessAnalyzer()
    analyzer.record_run(record)


# ---------------------------------------------------------------------------
# Post-session AI analysis
# ---------------------------------------------------------------------------


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """After test session: run AI analysis and/or generate tests if requested."""
    config = session.config

    if config.getoption("--qai-flakiness", default=False):
        _run_flakiness_report()

    spec_file = config.getoption("--qai-generate", default=None)
    if spec_file:
        _run_test_generation(spec_file)


def _run_flakiness_report() -> None:
    """Trigger flakiness analysis and print rich report."""
    from qai_framework.ai.flakiness_analyzer import FlakinessAnalyzer
    from qai_framework.core.models import FlakinessVerdict

    analyzer = FlakinessAnalyzer()

    console.print("\n")
    console.print(Panel("[bold cyan]QAI Flakiness Analysis[/bold cyan]", expand=False))

    try:
        results = asyncio.run(analyzer.analyze_all())
    except Exception as exc:
        console.print(f"[red]Flakiness analysis failed: {exc}[/red]")
        return

    if not results:
        console.print("[yellow]No tests with sufficient run history for analysis.[/yellow]")
        return

    table = Table(title="Flakiness Report", show_lines=True)
    table.add_column("Test", style="cyan", no_wrap=False)
    table.add_column("Verdict", style="bold")
    table.add_column("Confidence", justify="right")
    table.add_column("Pass Rate", justify="right")
    table.add_column("Reasoning")

    verdict_colors = {
        FlakinessVerdict.STABLE: "green",
        FlakinessVerdict.FLAKY: "red",
        FlakinessVerdict.INTERMITTENT: "yellow",
        FlakinessVerdict.ENVIRONMENT_DEPENDENT: "magenta",
        FlakinessVerdict.UNKNOWN: "dim",
    }

    for r in results:
        color = verdict_colors.get(r.verdict, "white")
        table.add_row(
            r.test_name,
            f"[{color}]{r.verdict.value}[/{color}]",
            f"{r.confidence:.0%}",
            f"{r.pass_rate:.0%} ({r.pass_count}/{r.run_count})",
            r.reasoning[:100] + ("..." if len(r.reasoning) > 100 else ""),
        )

    console.print(table)

    flaky = [r for r in results if r.verdict == FlakinessVerdict.FLAKY]
    if flaky:
        console.print(f"\n[red bold]{len(flaky)} flaky test(s) detected![/red bold]")
        for r in flaky:
            console.print(f"\n[red]• {r.test_name}[/red]")
            for rec in r.recommendations:
                console.print(f"  → {rec}")


def _run_test_generation(spec_file: str) -> None:
    """Generate test cases from a spec file and write them to disk."""
    import json as _json
    import yaml  # type: ignore[import-untyped]

    from qai_framework.ai.test_generator import TestCaseGenerator

    path = Path(spec_file)
    if not path.exists():
        console.print(f"[red]Spec file not found: {spec_file}[/red]")
        return

    console.print("\n")
    console.print(Panel("[bold cyan]QAI Test Generation[/bold cyan]", expand=False))

    raw = path.read_text()
    try:
        spec: dict[str, Any] = yaml.safe_load(raw) if path.suffix in {".yaml", ".yml"} else _json.loads(raw)
    except Exception as exc:
        console.print(f"[red]Failed to parse spec: {exc}[/red]")
        return

    generator = TestCaseGenerator()
    output_dir = Path("tests/ai_generated")
    output_dir.mkdir(parents=True, exist_ok=True)

    endpoints = spec.get("endpoints", [])
    for ep in endpoints:
        try:
            result = asyncio.run(
                generator.generate_from_endpoint(
                    method=ep.get("method", "GET"),
                    path=ep.get("path", "/"),
                    description=ep.get("description", ""),
                    request_schema=ep.get("request_schema"),
                    response_schema=ep.get("response_schema"),
                    base_url=spec.get("base_url", "https://api.example.com"),
                )
            )
            safe_name = ep.get("path", "endpoint").replace("/", "_").lstrip("_")
            out_file = output_dir / f"test_{ep.get('method', 'get').lower()}_{safe_name}.py"
            generator.write_test_file(result, str(out_file))
            console.print(
                f"[green]✓[/green] Generated {len(result.generated_cases)} tests → {out_file}"
            )
        except Exception as exc:
            console.print(f"[red]Failed for {ep}: {exc}[/red]")
