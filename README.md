# qai-test-framework

[![CI](https://github.com/douglasbonafe/qai-test-framework/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/douglasbonafe/qai-test-framework/actions/workflows/ci.yml)

> **Demo project, demo pipeline.** This repository is a portfolio demo, so its CI is a demo too. To save GitHub Actions minutes it does not run on every push or pull request: it runs on a schedule, on the 1st and 16th of each month (about every 15 days), and on demand from the Actions tab. To use it as a real gate, add `push` and `pull_request` triggers back to the workflow. GitHub pauses scheduled workflows after 60 days without repository activity; re-enable them from the Actions tab.

Tools for API test suites written with pytest:

- **Flakiness analysis.** A pytest plugin records every test outcome (with commit and
  environment), and a deterministic classifier labels each test `stable`, `broken`, `flaky`,
  `intermittent`, `environment_dependent` or `insufficient_data`, with the evidence behind
  the verdict.
- **Async HTTP and GraphQL clients** for writing the API tests, with a retry policy that
  never repeats a non-idempotent request after a timeout.
- **Optional LLM features** (Claude): a second-opinion review of flagged tests, and draft
  pytest cases generated from an endpoint spec. Both need an API key and are off by default.

The point of the classifier is to answer "is this red test a real regression or noise?" from
history instead of gut feeling: a test that fails on every run since one commit is a
regression, one that passes and fails on the *same* commit is flaky, one that only fails with
timeouts and connection resets points at infrastructure, and one that fails only in staging
points at configuration.

## Demo

`examples/order_service_history.json` holds 20 nightly runs of a fictional order service's API
suite (create order, partial refund, payment webhook, inventory reservation, coupons,
pagination, EU tax), shaped to contain one of each verdict.

```bash
uv sync
uv run qai report examples/order_service_history.json
```

The table ends with:

```
7 tests: 2 stable, 1 broken, 1 flaky, 1 intermittent, 1 environment_dependent, 1 insufficient_data; 2 need investigation
```

Add `--json` for machine-readable output, or `--strict` to exit 1 when any test's pass rate
is below the threshold (useful as a CI gate).

## Using it on your suite

```bash
pip install git+https://github.com/douglasbonafe/qai-test-framework   # registers the plugin

QAI_ENVIRONMENT=staging pytest --qai-track          # append outcomes to .qai_run_history.json
pytest --qai-track --qai-flakiness                  # ...and print verdicts after the run
qai report .qai_run_history.json --min-runs 10      # classify the history at any time
```

Each record carries the commit (`QAI_COMMIT`, falling back to `GITHUB_SHA`) and the
environment (`QAI_ENVIRONMENT`) when those are set. Without them, the same-commit and
per-environment rules simply do not fire.

### How verdicts are decided

Applied in order to a test's non-skipped runs, oldest first (see
`src/qai_framework/analysis/classifier.py`):

1. fewer than `min_runs` runs (default 5): `insufficient_data`
2. no failures: `stable`
3. no passes, or two or more failures since the last pass: `broken`
4. every run tagged with an environment, and each environment always passes or always fails:
   `environment_dependent`
5. every failure is a timeout, connection reset/refused or HTTP 429/502/503/504: `intermittent`
6. otherwise: `flaky`

Confidence is 0.5 + 0.45 x min(runs, 20)/20, plus 0.1 for a flaky test that passed and failed
on the same commit. `needs_investigation` means pass rate below `QAI_FLAKINESS_THRESHOLD`
(default 0.8). Extra patterns are reported when present: number of pass/fail flips, failed
runs being much slower than passing ones, the commits with both outcomes.

These are heuristics, not proof. A test that fails once in 200 runs needs a long history
before any rule sees it.

## HTTP and GraphQL clients

```python
from qai_framework.api import GraphQLClient, HTTPAPIClient

async def test_refund_is_capped(orders_base_url):
    async with HTTPAPIClient(orders_base_url, {"Authorization": "Bearer test"}) as api:
        resp = await api.post("/orders/ord_1/refunds", json={"amount": 999})
        assert resp.status_code == 422
```

Retries (`QAI_DEFAULT_RETRIES`, exponential backoff from `QAI_DEFAULT_RETRY_DELAY`): connection
errors are retried for every method; timeouts and 502/503/504 only for GET, PUT and DELETE;
everything else is returned as-is. Both clients accept an `httpx` transport, which is how the
tests run them against in-process fakes. `GraphQLClient` returns GraphQL `errors` on the
response, or raises with `raise_on_errors=True`.

## Optional: Claude features

```bash
uv sync --extra anthropic
export QAI_ANTHROPIC_API_KEY=...
uv run qai report examples/order_service_history.json --llm
uv run qai generate examples/order_service_api.yaml --out generated_tests
```

- `--llm` sends each test the classifier flagged (not `stable` or `insufficient_data`) with
  its recent runs to Claude and shows Claude's verdict, marked `(llm)`. Run counts and the
  investigation flag still come from the recorded history.
- `generate` asks Claude for pytest cases per endpoint and keeps only cases whose code parses,
  defines a `test_` function and contains an `assert`. The files are drafts: they expect an
  `api` fixture you provide and must be reviewed before use.

Model: `QAI_AI_MODEL` (default `claude-opus-5-5`). Requests enable server-side refusal
fallbacks. These paths are tested only against a scripted fake client; CI never calls the API.

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+.

```bash
uv sync                      # dev tools included; uv.lock pins every version
uv run pytest
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy
```

The tests cover the classifier rules and their boundaries, history persistence, the retry
policy and GraphQL error handling (against `httpx.MockTransport`), the pytest plugin (through
`pytester`, including a test that fails on every third run until the plugin calls it flaky),
the CLI on the demo history, and the LLM features' parsing and validation.

## CI

`.github/workflows/ci.yml` runs on the 1st and 16th of each month and on demand: ruff, ruff format,
mypy (strict), then the tests on Python 3.11, 3.12 and 3.13 and the demo report. It installs
from `uv.lock` without the `anthropic` extra and uses no secrets.

## License

MIT
