#!/usr/bin/env bash
# ============================================================
# QAI Framework — one-shot GitHub setup script
# Run this from your WSL terminal:
#   cd /mnt/c/Users/dsbon/OneDrive/Documentos/Claude/Projects/Portfolio
#   bash qai-test-framework/setup-github.sh
# ============================================================
set -euo pipefail

REPO_NAME="qai-test-framework"
WIN_SRC="/mnt/c/Users/dsbon/OneDrive/Documentos/Claude/Projects/Portfolio/${REPO_NAME}"
WSL_DEST="$HOME/${REPO_NAME}"
GITHUB_USER="dsbonafe"

echo "==> Copying project from Windows to WSL home..."
rm -rf "$WSL_DEST"
cp -r "$WIN_SRC" "$WSL_DEST"
cd "$WSL_DEST"

# Remove the Windows .git stub if it exists
rm -rf .git

echo "==> Initializing git repo..."
git init -b main
git config user.email "dsbonafe@gmail.com"
git config user.name "Douglas Bonafe"

echo "==> Commit 1/5: project scaffold + configuration"
git add pyproject.toml .env.example .gitignore README.md
git commit -m "feat: initial project scaffold and configuration

- pyproject.toml with hatchling build, ruff, mypy, pytest config
- .env.example documenting all QAI_ environment variables
- .gitignore for Python, pytest, and framework runtime files
- README.md with full usage documentation"

echo "==> Commit 2/5: core module (models, config, exceptions)"
git add src/qai_framework/__init__.py \
        src/qai_framework/__version__.py \
        src/qai_framework/core/
git commit -m "feat(core): add models, config, and exceptions

- Pydantic v2 models for HTTP requests/responses, GraphQL, test run records,
  flakiness analysis results, and generated test cases
- pydantic-settings configuration with QAI_ env prefix
- Typed exception hierarchy rooted at QAIFrameworkError"

echo "==> Commit 3/5: API clients (HTTP + GraphQL)"
git add src/qai_framework/api/
git commit -m "feat(api): add async HTTP and GraphQL clients

- HTTPAPIClient wraps httpx with tenacity retry, elapsed_ms capture,
  and convenience methods (get/post/put/patch/delete)
- GraphQLClient supports query, mutate, introspect with structured responses
- Both implement async context manager protocol"

echo "==> Commit 4/5: AI module (providers, flakiness analyzer, test generator)"
git add src/qai_framework/ai/
git commit -m "feat(ai): add AI provider abstraction, flakiness analyzer, and test generator

- Abstract AIProvider base (DIP) with Anthropic and OpenAI implementations
- AIProviderFactory with OCP-friendly registry
- FlakinessAnalyzer: records run history, triggers AI analysis after min runs,
  returns FlakinessVerdict with confidence and recommendations
- TestCaseGenerator: generates pytest test cases from REST endpoints or
  GraphQL schemas/introspection; supports writing to disk"

echo "==> Commit 5/5: pytest plugin, tests, CI workflow, examples"
git add src/qai_framework/plugins/ \
        tests/ \
        examples/ \
        .github/
git commit -m "feat(ci): add pytest plugin, test suites, and GitHub Actions workflow

- pytest plugin registers --qai-track, --qai-flakiness, --qai-generate options
- run tracking hook captures outcomes into .qai_run_history.json
- post-session hooks trigger AI analysis and test generation
- tests/unit: model, config, exception unit tests (no external calls)
- tests/api: HTTPAPIClient integration tests against httpbin.org
- tests/graphql: GraphQLClient integration tests against SpaceX public API
- .github/workflows/ci.yml: lint, unit (matrix 3.10-3.12), integration,
  AI flakiness (scheduled), AI generation (manual trigger)"

echo "==> Checking gh CLI..."
if ! command -v gh &>/dev/null; then
  echo "Installing gh CLI..."
  type -p curl >/dev/null || sudo apt install -y curl
  curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
    | sudo dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg
  sudo chmod go+r /usr/share/keyrings/githubcli-archive-keyring.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
    | sudo tee /etc/apt/sources.list.d/github-cli.list > /dev/null
  sudo apt update -q && sudo apt install gh -y
fi

echo ""
echo "==> Authenticating with GitHub..."
echo "    (browser will open — follow the prompts)"
gh auth login --web -h github.com

echo ""
echo "==> Creating public GitHub repository..."
gh repo create "${GITHUB_USER}/${REPO_NAME}" \
  --public \
  --description "AI-powered API and GraphQL test automation framework with flakiness detection and test case generation" \
  --push \
  --source .

echo ""
echo "============================================================"
echo "Done!"
echo "Repository: https://github.com/${GITHUB_USER}/${REPO_NAME}"
echo ""
echo "Next steps:"
echo "  1. Add secret QAI_ANTHROPIC_API_KEY in GitHub Settings > Secrets"
echo "  2. pip install -e '.[dev]' to install locally"
echo "  3. cp .env.example .env  and fill in your API key"
echo "  4. pytest tests/unit/ to verify setup"
echo "============================================================"
