"""Tests for config_resolver module."""

import os
import pytest
from log_monitor.config_resolver import resolve_env_vars, ConfigResolverError


class TestResolveEnvVars:
    """Tests for resolve_env_vars function."""

    def test_substitutes_simple_env_var(self, monkeypatch):
        """${VAR} is replaced with environment variable value."""
        monkeypatch.setenv("TEST_API_KEY", "secret123")

        config = {"api_key": "${TEST_API_KEY}"}
        result = resolve_env_vars(config)

        assert result == {"api_key": "secret123"}

    def test_preserves_non_variable_strings(self):
        """Strings without ${} are unchanged."""
        config = {"name": "plain-value", "count": 42}
        result = resolve_env_vars(config)

        assert result == {"name": "plain-value", "count": 42}
