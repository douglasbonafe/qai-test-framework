"""AI-powered test case generator for REST APIs and GraphQL schemas."""

from __future__ import annotations

import json
import re
from typing import Any

from qai_framework.ai.base_provider import AIProvider
from qai_framework.ai.provider_factory import AIProviderFactory
from qai_framework.core.config import Settings, get_settings
from qai_framework.core.exceptions import AIValidatorError
from qai_framework.core.models import GeneratedTestCase, TestGenerationResult

_SYSTEM_PROMPT = """\
You are a senior QA engineer expert in API testing, GraphQL testing, and pytest.
Given an API endpoint description or GraphQL schema, generate comprehensive pytest test cases.

Focus on:
- Happy path scenarios
- Error cases (4xx, 5xx, validation errors)
- Edge cases (empty inputs, boundary values, null fields)
- Security (unauthorized access, injection attempts)
- Performance characteristics worth asserting

Respond ONLY with valid JSON matching this schema:
{
  "generated_cases": [
    {
      "title": "descriptive test title",
      "description": "what this test verifies",
      "test_code": "complete pytest async def test_... function using httpx or GraphQL client",
      "priority": "low|medium|high|critical",
      "tags": ["tag1", "tag2"],
      "rationale": "why this test matters",
      "covers_scenario": "scenario category"
    }
  ],
  "coverage_gaps": ["gap1", "gap2"],
  "total_suggested": 10
}

In test_code, use these imports at the top of each snippet:
  import pytest
  from qai_framework.api.client import HTTPAPIClient
  from qai_framework.api.graphql_client import GraphQLClient

Use pytest.mark.api or pytest.mark.graphql appropriately.
Use async def with pytest-asyncio.
"""


class TestCaseGenerator:
    """
    Generates pytest test cases using AI from API/GraphQL specs.

    Responsibilities (SRP):
    - Accept endpoint descriptions or GraphQL schemas
    - Format prompts for AI consumption
    - Parse AI output into typed GeneratedTestCase models
    - Write generated test files to disk (optional)

    Satisfies OCP: extend by subclassing and overriding _build_prompt().
    """

    def __init__(
        self,
        provider: AIProvider | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._provider = provider or AIProviderFactory.create(self._settings)

    async def generate_from_endpoint(
        self,
        method: str,
        path: str,
        description: str,
        request_schema: dict[str, Any] | None = None,
        response_schema: dict[str, Any] | None = None,
        base_url: str = "https://api.example.com",
    ) -> TestGenerationResult:
        """
        Generate test cases for a REST API endpoint.

        Args:
            method: HTTP method (GET, POST, etc.)
            path: URL path (e.g., /users/{id})
            description: Human description of what the endpoint does
            request_schema: Optional JSON schema for the request body
            response_schema: Optional JSON schema for the response
            base_url: Base URL for generated test code

        Returns:
            TestGenerationResult with generated test cases and coverage gaps.
        """
        prompt = self._build_rest_prompt(
            method=method,
            path=path,
            description=description,
            request_schema=request_schema,
            response_schema=response_schema,
            base_url=base_url,
        )
        return await self._execute(source_description=f"{method} {path}", prompt=prompt)

    async def generate_from_graphql_schema(
        self,
        schema_sdl: str,
        operation_name: str,
        operation_type: str = "query",
        endpoint: str = "https://api.example.com/graphql",
    ) -> TestGenerationResult:
        """
        Generate test cases from a GraphQL schema fragment.

        Args:
            schema_sdl: Schema Definition Language string
            operation_name: The query/mutation name to test
            operation_type: "query" or "mutation"
            endpoint: GraphQL endpoint URL for generated test code

        Returns:
            TestGenerationResult with generated test cases and coverage gaps.
        """
        prompt = self._build_graphql_prompt(
            schema_sdl=schema_sdl,
            operation_name=operation_name,
            operation_type=operation_type,
            endpoint=endpoint,
        )
        return await self._execute(
            source_description=f"GraphQL {operation_type}: {operation_name}",
            prompt=prompt,
        )

    async def generate_from_introspection(
        self,
        introspection_data: dict[str, Any],
        endpoint: str = "https://api.example.com/graphql",
        max_operations: int = 5,
    ) -> list[TestGenerationResult]:
        """
        Generate tests for multiple operations from a full introspection result.

        Args:
            introspection_data: Result of GraphQL introspection query
            endpoint: GraphQL endpoint URL
            max_operations: Maximum operations to generate tests for

        Returns:
            List of TestGenerationResult, one per operation.
        """
        schema = introspection_data.get("__schema", {})
        query_type = schema.get("queryType", {}).get("name", "Query")
        mutation_type = (schema.get("mutationType") or {}).get("name")

        operations: list[tuple[str, str]] = []  # (name, type)
        for type_def in schema.get("types", []):
            if type_def.get("name") == query_type:
                for field in (type_def.get("fields") or [])[:max_operations]:
                    operations.append((field["name"], "query"))
            if mutation_type and type_def.get("name") == mutation_type:
                for field in (type_def.get("fields") or [])[:max_operations]:
                    operations.append((field["name"], "mutation"))

        results = []
        for op_name, op_type in operations:
            result = await self.generate_from_graphql_schema(
                schema_sdl=json.dumps(introspection_data, indent=2)[:3000],
                operation_name=op_name,
                operation_type=op_type,
                endpoint=endpoint,
            )
            results.append(result)
        return results

    def write_test_file(
        self,
        result: TestGenerationResult,
        output_path: str,
    ) -> None:
        """Write generated test cases to a Python file."""
        import textwrap
        from pathlib import Path

        lines = [
            '"""Auto-generated test cases by QAI Framework."""',
            "# DO NOT EDIT — regenerate with: pytest --qai-generate",
            "",
            "import pytest",
            "from qai_framework.api.client import HTTPAPIClient",
            "from qai_framework.api.graphql_client import GraphQLClient",
            "",
            "",
        ]
        for case in result.generated_cases:
            lines.append(f"# {case.title}")
            lines.append(f"# Priority: {case.priority} | Tags: {', '.join(case.tags)}")
            lines.append(f"# Covers: {case.covers_scenario}")
            lines.append(textwrap.dedent(case.test_code))
            lines.append("")

        Path(output_path).write_text("\n".join(lines))

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _execute(self, source_description: str, prompt: str) -> TestGenerationResult:
        """Run AI completion and parse the response."""
        raw = await self._provider.complete(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=prompt,
        )
        parsed = self._parse_response(raw)
        cases = [GeneratedTestCase(**c) for c in parsed.get("generated_cases", [])]
        # Respect max cases setting
        cases = cases[: self._settings.test_generation_max_cases]
        return TestGenerationResult(
            source_description=source_description,
            generated_cases=cases,
            coverage_gaps=parsed.get("coverage_gaps", []),
            total_suggested=parsed.get("total_suggested", len(cases)),
        )

    def _build_rest_prompt(
        self,
        method: str,
        path: str,
        description: str,
        request_schema: dict[str, Any] | None,
        response_schema: dict[str, Any] | None,
        base_url: str,
    ) -> str:
        parts = [
            f"Endpoint: {method.upper()} {path}",
            f"Base URL: {base_url}",
            f"Description: {description}",
        ]
        if request_schema:
            parts.append(f"Request schema:\n{json.dumps(request_schema, indent=2)}")
        if response_schema:
            parts.append(f"Response schema:\n{json.dumps(response_schema, indent=2)}")
        parts.append(
            f"\nGenerate up to {self._settings.test_generation_max_cases} pytest test cases. "
            "Return the JSON schema as instructed."
        )
        return "\n\n".join(parts)

    def _build_graphql_prompt(
        self,
        schema_sdl: str,
        operation_name: str,
        operation_type: str,
        endpoint: str,
    ) -> str:
        return (
            f"GraphQL {operation_type}: {operation_name}\n"
            f"Endpoint: {endpoint}\n\n"
            f"Schema:\n{schema_sdl}\n\n"
            f"Generate up to {self._settings.test_generation_max_cases} pytest test cases "
            "covering happy path, errors, and edge cases. Return the JSON schema as instructed."
        )

    @staticmethod
    def _parse_response(raw: str) -> dict[str, Any]:
        cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise AIValidatorError(
                f"AI returned non-JSON response: {raw[:200]}"
            ) from exc
