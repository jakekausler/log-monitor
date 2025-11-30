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

    def test_resolves_nested_dicts(self, monkeypatch):
        """Resolves variables in nested dictionaries."""
        monkeypatch.setenv("DB_HOST", "localhost")
        monkeypatch.setenv("DB_PORT", "5432")

        config = {
            "database": {
                "host": "${DB_HOST}",
                "port": "${DB_PORT}",
            }
        }
        result = resolve_env_vars(config)

        assert result == {
            "database": {
                "host": "localhost",
                "port": "5432",
            }
        }

    def test_resolves_lists(self, monkeypatch):
        """Resolves variables in lists."""
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")

        config = {
            "emails": ["${ADMIN_EMAIL}", "user@example.com"]
        }
        result = resolve_env_vars(config)

        assert result == {
            "emails": ["admin@example.com", "user@example.com"]
        }

    def test_preserves_non_string_types(self):
        """Non-string values (int, bool, None) are unchanged."""
        config = {
            "port": 8080,
            "enabled": True,
            "data": None,
        }
        result = resolve_env_vars(config)

        assert result == config

    def test_resolves_multiple_vars_in_string(self, monkeypatch):
        """Multiple ${VAR} in one string are all resolved."""
        monkeypatch.setenv("PROTO", "https")
        monkeypatch.setenv("HOST", "api.example.com")

        config = {"url": "${PROTO}://${HOST}/v1"}
        result = resolve_env_vars(config)

        assert result == {"url": "https://api.example.com/v1"}
