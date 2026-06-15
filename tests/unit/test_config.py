"""Unit tests for Settings configuration."""

from __future__ import annotations

import pytest

from qai_framework.core.config import AIProvider, Settings, get_settings


class TestSettings:
    def test_default_ai_provider(self):
        s = Settings()
        assert s.ai_provider == AIProvider.ANTHROPIC

    def test_default_timeout(self):
        s = Settings()
        assert s.default_timeout == 30.0

    def test_get_settings_cached(self):
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("QAI_DEFAULT_TIMEOUT", "99.0")
        s = Settings()
        assert s.default_timeout == 99.0

    def test_flakiness_threshold_bounds(self):
        with pytest.raises(Exception):
            Settings(flakiness_threshold=1.5)
