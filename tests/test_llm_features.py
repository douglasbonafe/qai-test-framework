"""LLM features with a scripted provider: checks our prompt building, parsing and validation."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from qai_framework.ai.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from qai_framework.ai.base_provider import AIProvider, parse_json_object
from qai_framework.ai.llm_review import LLMFlakinessReviewer
from qai_framework.ai.test_generator import (
    TestCaseGenerator,
    generated_file_name,
    validate_test_code,
    write_test_file,
)
from qai_framework.analysis.classifier import classify
from qai_framework.cli import main
from qai_framework.core.config import Settings
from qai_framework.core.exceptions import AIProviderError, ConfigurationError
from qai_framework.core.models import FlakinessVerdict

from .conftest import runs


class ScriptedProvider(AIProvider):
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[tuple[str, str]] = []

    @property
    def model_name(self) -> str:
        return "scripted"

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.prompts.append((system_prompt, user_prompt))
        return self.answers.pop(0)


REVIEW = (
    '{"verdict": "intermittent", "confidence": 0.7, "reasoning": "payment sandbox timeouts",'
    ' "patterns_detected": ["timeouts at 02:00 UTC"], "recommendations": ["stub the PSP"]}'
)


# --- JSON parsing ---------------------------------------------------------------------------


def test_parse_json_accepts_one_code_fence() -> None:
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}


@pytest.mark.parametrize("raw", ['Sure! {"a": 1}', "[1]", "```\nnot json\n```"])
def test_parse_json_rejects_other_shapes(raw: str) -> None:
    with pytest.raises(AIProviderError):
        parse_json_object(raw)


# --- flakiness review -----------------------------------------------------------------------


async def test_review_replaces_verdict_but_keeps_counts_from_history() -> None:
    history = runs("PPFPPFPP")
    heuristic = classify("t", history)
    provider = ScriptedProvider(REVIEW)

    reviewed = await LLMFlakinessReviewer(provider).review(heuristic, history)

    assert reviewed.verdict is FlakinessVerdict.INTERMITTENT
    assert reviewed.source == "llm"
    assert (reviewed.run_count, reviewed.pass_count, reviewed.fail_count) == (8, 6, 2)
    assert reviewed.needs_investigation is heuristic.needs_investigation
    assert reviewed.recommendations == ["stub the PSP"]
    assert "Heuristic verdict: flaky" in provider.prompts[0][1]


async def test_stable_tests_are_not_sent_to_the_model() -> None:
    provider = ScriptedProvider()
    heuristic = classify("t", runs("PPPPP"))

    assert await LLMFlakinessReviewer(provider).review(heuristic, runs("PPPPP")) is heuristic
    assert provider.prompts == []


async def test_prompt_contains_only_the_latest_50_runs() -> None:
    history = runs("PF" * 40)
    provider = ScriptedProvider(REVIEW)
    await LLMFlakinessReviewer(provider).review(classify("t", history), history)

    prompt = provider.prompts[0][1]
    assert "Most recent 50 runs" in prompt
    assert history[-1].timestamp.isoformat() in prompt
    assert history[29].timestamp.isoformat() not in prompt


@pytest.mark.parametrize(
    "answer",
    [
        '{"verdict": "catastrophic", "confidence": 0.5, "reasoning": "x"}',
        '{"verdict": "flaky", "confidence": 1.5, "reasoning": "x"}',
        '{"verdict": "insufficient_data", "confidence": 0.5, "reasoning": "x"}',
        '{"verdict": "flaky", "reasoning": "x"}',
    ],
)
async def test_unusable_reviews_raise(answer: str) -> None:
    history = runs("PPFPPFPP")
    with pytest.raises(AIProviderError, match="Unusable review"):
        await LLMFlakinessReviewer(ScriptedProvider(answer)).review(classify("t", history), history)


# --- test generation ------------------------------------------------------------------------

GOOD = (
    "async def test_create_order(api):\n    resp = await api.post('/orders', json={})\n"
    "    assert resp.status_code == 422\n"
)


def case(title: str, code: str, priority: str = "high") -> str:
    import json

    return json.dumps(
        {
            "title": title,
            "description": "d",
            "test_code": code,
            "priority": priority,
            "tags": ["orders"],
        }
    )


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        (GOOD, None),
        ("async def test_x(api):\n    assert (", "syntax error"),
        ("def helper():\n    assert True\n", "no top-level test_ function"),
        ("async def test_x(api):\n    await api.get('/orders')\n", "no assert statement"),
    ],
)
def test_validate_test_code(code: str, problem: str | None) -> None:
    reason = validate_test_code(code)
    assert reason is None if problem is None else problem in (reason or "")


def test_generated_file_name_is_a_safe_module_name() -> None:
    name = generated_file_name("post", "/orders/{order_id}/refunds")
    assert name == "test_post_orders_order_id_refunds.py"
    assert name.removesuffix(".py").isidentifier()


async def test_generator_keeps_valid_cases_up_to_the_limit(settings: Settings) -> None:
    settings = settings.model_copy(update={"test_generation_max_cases": 2})
    cases = [
        case("a", GOOD),
        case("broken", "def test_b(:"),
        case("b", GOOD.replace("order", "o2")),
        case("c", GOOD.replace("order", "o3")),
        case("bad priority", GOOD, "urgent"),
    ]
    answer = '{"generated_cases": [' + ",".join(cases) + '], "coverage_gaps": ["auth"]}'
    provider = ScriptedProvider(answer)

    result = await TestCaseGenerator(provider, settings).generate_from_endpoint(
        {
            "method": "post",
            "path": "/orders",
            "description": "Create an order",
            "request_schema": {"type": "object", "required": ["lines"]},
        }
    )

    assert [c.title for c in result.generated_cases] == ["a", "b"]
    assert len(result.rejected_cases) == 2
    assert result.rejected_cases[0].startswith("broken: syntax error")
    assert result.coverage_gaps == ["auth"]
    assert result.source_description == "POST /orders"
    assert '"required": [\n    "lines"' in provider.prompts[0][1]
    assert "at most 2 test cases" in provider.prompts[0][1]


async def test_written_file_is_valid_python_with_the_accepted_tests(
    settings: Settings, tmp_path: Path
) -> None:
    answer = '{"generated_cases": [' + case("a", GOOD) + "]}"
    gen = TestCaseGenerator(ScriptedProvider(answer), settings)
    result = await gen.generate_from_endpoint({"method": "POST", "path": "/orders"})

    target = write_test_file(result, tmp_path / "out", "POST", "/orders")

    tree = ast.parse(target.read_text())
    names = [n.name for n in tree.body if isinstance(n, ast.AsyncFunctionDef)]
    assert target.name == "test_post_orders.py"
    assert names == ["test_create_order"]


def test_cli_generate_writes_one_file_per_endpoint(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = Path(__file__).resolve().parents[1] / "examples" / "order_service_api.yaml"
    answers = ['{"generated_cases": [' + case("a", GOOD) + "]}"] * 2
    provider = ScriptedProvider(*answers)

    code = main(["generate", str(spec), "--out", str(tmp_path)], lambda s: provider, settings)

    assert code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "test_post_orders.py",
        "test_post_orders_order_id_refunds.py",
    ]
    assert "POST /orders/{order_id}/refunds: 1 test(s)" in capsys.readouterr().out


# --- Anthropic provider (fake SDK client) ---------------------------------------------------


class FakeMessages:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.response, self.error, self.calls = response, error, []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def fake_client(messages: FakeMessages) -> Any:
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def block(kind: str, text: str = "") -> SimpleNamespace:
    if kind == "thinking":  # like the SDK's ThinkingBlock: no .text attribute
        return SimpleNamespace(type="thinking", thinking="", signature="sig")
    return SimpleNamespace(type=kind, text=text)


async def test_anthropic_request_shape_and_text_extraction(settings: Settings) -> None:
    messages = FakeMessages(
        SimpleNamespace(
            stop_reason="end_turn",
            content=[block("thinking"), block("text", '{"a": '), block("text", "1}")],
        )
    )
    provider = AnthropicProvider(settings, client=fake_client(messages))

    assert await provider.complete("sys", "user") == '{"a": 1}'
    call = messages.calls[0]
    assert call["model"] == settings.ai_model == "claude-opus-5-5"
    assert call["system"] == "sys"
    assert call["messages"] == [{"role": "user", "content": "user"}]
    assert (call["betas"], call["fallbacks"]) == ([FALLBACK_BETA], "default")


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (SimpleNamespace(stop_reason="refusal", content=[]), "declined"),
        (SimpleNamespace(stop_reason="max_tokens", content=[block("thinking")]), "no text"),
    ],
)
async def test_anthropic_unusable_responses_raise(
    settings: Settings, response: Any, message: str
) -> None:
    provider = AnthropicProvider(settings, client=fake_client(FakeMessages(response)))
    with pytest.raises(AIProviderError, match=message):
        await provider.complete("s", "u")


async def test_anthropic_sdk_errors_are_wrapped(settings: Settings) -> None:
    provider = AnthropicProvider(
        settings, client=fake_client(FakeMessages(error=RuntimeError("429")))
    )
    with pytest.raises(AIProviderError, match="Claude API call failed: 429"):
        await provider.complete("s", "u")


def test_anthropic_requires_an_api_key(settings: Settings) -> None:
    with pytest.raises(ConfigurationError, match="QAI_ANTHROPIC_API_KEY"):
        AnthropicProvider(settings)
