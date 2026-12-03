"""Render flakiness results as a terminal table or JSON."""

from __future__ import annotations

import json
from collections import Counter

from rich.console import Console
from rich.table import Table

from qai_framework.core.models import FlakinessAnalysisResult, FlakinessVerdict

_COLORS = {
    FlakinessVerdict.BROKEN: "red",
    FlakinessVerdict.FLAKY: "red",
    FlakinessVerdict.INTERMITTENT: "yellow",
    FlakinessVerdict.ENVIRONMENT_DEPENDENT: "magenta",
    FlakinessVerdict.INSUFFICIENT_DATA: "dim",
    FlakinessVerdict.STABLE: "green",
}


def summary_line(results: list[FlakinessAnalysisResult]) -> str:
    counts = Counter(r.verdict for r in results)
    parts = [f"{counts[v]} {v.value}" for v in FlakinessVerdict if counts[v]]
    flagged = sum(r.needs_investigation for r in results)
    return f"{len(results)} tests: {', '.join(parts) or 'none'}; {flagged} need investigation"


def render_table(results: list[FlakinessAnalysisResult], console: Console) -> None:
    table = Table(title="Flakiness report", show_lines=True)
    table.add_column("Test", style="cyan", overflow="fold")
    table.add_column("Verdict")
    table.add_column("Pass rate", justify="right")
    table.add_column("Conf.", justify="right")
    table.add_column("Why")
    for r in results:
        color = _COLORS[r.verdict]
        why = r.reasoning
        if r.patterns_detected:
            why += "\n- " + "\n- ".join(r.patterns_detected)
        table.add_row(
            r.test_name,
            f"[{color}]{r.verdict.value}[/{color}]" + (" (llm)" if r.source == "llm" else ""),
            f"{r.pass_count}/{r.run_count}",
            f"{r.confidence:.2f}",
            why,
        )
    console.print(table)
    console.print(summary_line(results))


def to_json(results: list[FlakinessAnalysisResult]) -> str:
    return json.dumps(
        [{**r.model_dump(mode="json"), "pass_rate": round(r.pass_rate, 4)} for r in results],
        indent=2,
    )


def plain_lines(results: list[FlakinessAnalysisResult]) -> list[str]:
    """One line per test, for places without rich rendering (the pytest terminal summary)."""
    lines = [
        f"{r.verdict.value:<22} {r.pass_count}/{r.run_count:<4} {r.test_name}: {r.reasoning}"
        for r in results
    ]
    lines.append(summary_line(results))
    return lines
