# QAI Test Framework

AI-powered API and GraphQL test automation framework built on pytest.

## Features

- **Async HTTP client** — built on `httpx` with automatic retries and response capture
- **GraphQL client** — query, mutate, and introspect with structured response models
- **AI flakiness detection** — analyzes run history and classifies tests as `stable`, `flaky`, `intermittent`, or `environment_dependent`
- **AI test generation** — generates pytest test cases from REST endpoint descriptions or GraphQL schemas
- **Pytest plugin** — hooks for run tracking, rich reporting, and CI integration
- **SOLID architecture** — SRP, OCP, LSP, ISP, DIP throughout
- **Multi-provider AI** — Anthropic (Claude) or OpenAI, swappable via config

---

## Requirements

- Python 3.10+
- An Anthropic or OpenAI API key (for AI features)

---

## Installation

```bash
git clone https://github.com/dsbonafe/qai-test-framework.git
cd qai-test-framework

python -m venv .venv
source .venv/bin/activate

pip install -e ".[dev]"
```

Copy and fill in your environment:

```bash
cp .env.example .env
# edit .env — set QAI_ANTHROPIC_API_KEY or QAI_OPENAI_API_KEY
```

---

## Running tests

```bash
# Unit tests only (no external calls, no API key needed)
pytest tests/unit/

# API integration tests
pytest tests/api/ -m api

# GraphQL integration tests
pytest tests/graphql/ -m graphql

# Full suite with run tracking (builds history for flakiness analysis)
pytest --qai-track

# Full suite + AI flakiness report after session
pytest --qai-track --qai-flakiness

# Generate test cases from a spec file
pytest --qai-generate examples/example_api_spec.yaml
```

---

## Configuration

All settings use the `QAI_` prefix. Set them in `.env` or as environment variables.

| Variable | Default | Description |
|---|---|---|
| `QAI_AI_PROVIDER` | `anthropic` | `anthropic` or `openai` |
| `QAI_ANTHROPIC_API_KEY` | — | Anthropic API key |
| `QAI_OPENAI_API_KEY` | — | OpenAI API key |
| `QAI_AI_MODEL_ANTHROPIC` | `claude-3-5-haiku-20241022` | Anthropic model |
| `QAI_AI_MODEL_OPENAI` | `gpt-4o-mini` | OpenAI model |
| `QAI_FLAKINESS_MIN_RUNS` | `5` | Min runs before analysis |
| `QAI_FLAKINESS_THRESHOLD` | `0.8` | Pass rate below this triggers investigation |
| `QAI_TEST_GENERATION_MAX_CASES` | `10` | Max cases generated per endpoint |
| `QAI_DEFAULT_TIMEOUT` | `30.0` | HTTP timeout in seconds |

---

## Architecture

```
src/qai_framework/
├── core/
│   ├── config.py          # pydantic-settings configuration
│   ├── models.py          # Pydantic request/response/analysis models
│   └── exceptions.py      # Typed exception hierarchy
├── api/
│   ├── client.py          # Async HTTP client (httpx + tenacity)
│   └── graphql_client.py  # GraphQL client
├── ai/
│   ├── base_provider.py   # Abstract AIProvider (DIP)
│   ├── anthropic_provider.py
│   ├── openai_provider.py
│   ├── provider_factory.py  # OCP-friendly factory
│   ├── flakiness_analyzer.py
│   └── test_generator.py
└── plugins/
    └── pytest_plugin.py   # Pytest hooks and CLI options
```

---

## AI Flakiness Detection

The framework records every test outcome (`--qai-track`) and stores it in `.qai_run_history.json`. After enough runs (`QAI_FLAKINESS_MIN_RUNS`), it sends the history to an AI model which returns:

```json
{
  "verdict": "flaky",
  "confidence": 0.92,
  "reasoning": "Test passes 6/10 runs with no pattern in timing...",
  "patterns_detected": ["no timing correlation", "random assertion failures"],
  "recommendations": ["add retry decorator", "check external dependency stability"]
}
```

---

## AI Test Generation

Point the generator at a YAML spec or a GraphQL schema and it writes runnable pytest files:

```bash
pytest --qai-generate examples/example_api_spec.yaml
# → tests/ai_generated/test_get__posts_{id}.py
# → tests/ai_generated/test_post__posts.py
```

---

## CI/CD

GitHub Actions workflow at `.github/workflows/ci.yml`:

| Job | Trigger | What it does |
|---|---|---|
| `lint` | push/PR | ruff + mypy |
| `unit-tests` | push/PR | matrix across Python 3.10–3.12 |
| `integration-tests` | push/PR | API + GraphQL tests with run tracking |
| `flakiness-analysis` | schedule (daily 02:00 UTC) / manual | AI analysis of run history |
| `ai-test-generation` | manual (`workflow_dispatch`) | Generate tests from spec |

### Required Secrets

Set these in **Settings → Secrets → Actions**:

- `QAI_ANTHROPIC_API_KEY` — for flakiness analysis and test generation

---

## Extending the framework

**Add a new AI provider:**
1. Create `src/qai_framework/ai/my_provider.py` subclassing `AIProvider`
2. Register it in `AIProviderFactory._REGISTRY`
3. Add the enum value to `AIProvider` in `config.py`

**Add custom fixtures:**
Create a `conftest.py` in your test directory and inject `HTTPAPIClient` or `GraphQLClient`.

---

## License

MIT
