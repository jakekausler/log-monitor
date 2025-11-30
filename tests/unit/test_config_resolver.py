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

    def test_substitutes_with_default_when_var_set(self, monkeypatch):
        """${VAR:-default} uses env value when set."""
        monkeypatch.setenv("MODEL", "gpt-4")

        config = {"model": "${MODEL:-gpt-4o-mini}"}
        result = resolve_env_vars(config)

        assert result == {"model": "gpt-4"}

    def test_uses_default_when_var_not_set(self):
        """${VAR:-default} uses default when var not set."""
        config = {"model": "${UNSET_MODEL:-gpt-4o-mini}"}
        result = resolve_env_vars(config)

        assert result == {"model": "gpt-4o-mini"}

    def test_empty_default_is_valid(self):
        """${VAR:-} uses empty string as default."""
        config = {"optional": "${UNSET_VAR:-}"}
        result = resolve_env_vars(config)

        assert result == {"optional": ""}

    def test_raises_error_for_missing_required_var(self):
        """${VAR} without default raises ConfigResolverError."""
        config = {"api_key": "${MISSING_REQUIRED_VAR}"}

        with pytest.raises(ConfigResolverError) as exc_info:
            resolve_env_vars(config)

        assert "MISSING_REQUIRED_VAR" in str(exc_info.value)
        assert "not set" in str(exc_info.value)
