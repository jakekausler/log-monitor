# Phase 1: Config Foundation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add environment variable substitution (`${VAR}` and `${VAR:-default}`) to config loading and create a sample config workflow.

**Architecture:** Create a config resolver module that processes the parsed YAML dict, recursively substituting environment variable references. The resolver runs after YAML parsing but before dataclass construction.

**Tech Stack:** Python stdlib (re, os), existing dotenv integration

---

## Task 1: Environment Variable Resolver - Basic Substitution

**Files:**
- Create: `src/log_monitor/config_resolver.py`
- Test: `tests/unit/test_config_resolver.py`

**Step 1: Write the failing test for basic `${VAR}` substitution**

```python
# tests/unit/test_config_resolver.py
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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config_resolver.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'log_monitor.config_resolver'`

**Step 3: Write minimal implementation**

```python
# src/log_monitor/config_resolver.py
"""Environment variable resolution for configuration."""

import os
import re
from typing import Any


class ConfigResolverError(Exception):
    """Error during config resolution."""
    pass


# Pattern matches ${VAR} or ${VAR:-default}
ENV_VAR_PATTERN = re.compile(r'\$\{([^}:]+)(?::-([^}]*))?\}')


def resolve_env_vars(config: dict[str, Any], env: dict[str, str] | None = None) -> dict[str, Any]:
    """Resolve environment variable references in config.

    Args:
        config: Configuration dictionary with potential ${VAR} references.
        env: Environment dict to use. Defaults to os.environ.

    Returns:
        New config dict with variables resolved.

    Raises:
        ConfigResolverError: If required variable is not set.
    """
    if env is None:
        env = dict(os.environ)

    return _resolve_value(config, env)


def _resolve_value(value: Any, env: dict[str, str]) -> Any:
    """Recursively resolve environment variables in a value."""
    if isinstance(value, dict):
        return {k: _resolve_value(v, env) for k, v in value.items()}
    elif isinstance(value, list):
        return [_resolve_value(item, env) for item in value]
    elif isinstance(value, str):
        return _resolve_string(value, env)
    else:
        return value


def _resolve_string(value: str, env: dict[str, str]) -> str:
    """Resolve environment variables in a string."""
    def replacer(match: re.Match) -> str:
        var_name = match.group(1)
        default = match.group(2)

        if var_name in env:
            return env[var_name]
        elif default is not None:
            return default
        else:
            raise ConfigResolverError(
                f"Environment variable '{var_name}' is not set and has no default"
            )

    return ENV_VAR_PATTERN.sub(replacer, value)
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config_resolver.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add src/log_monitor/config_resolver.py tests/unit/test_config_resolver.py
git commit -m "feat: add config resolver with basic env var substitution"
```

---

## Task 2: Environment Variable Resolver - Default Values

**Files:**
- Modify: `tests/unit/test_config_resolver.py`

**Step 1: Write the failing test for `${VAR:-default}` syntax**

Add to `tests/unit/test_config_resolver.py`:

```python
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
```

**Step 2: Run test to verify it passes (already implemented)**

Run: `uv run pytest tests/unit/test_config_resolver.py -v`
Expected: PASS (5 tests) - default handling was already implemented

**Step 3: Commit tests**

```bash
git add tests/unit/test_config_resolver.py
git commit -m "test: add tests for env var default value syntax"
```

---

## Task 3: Environment Variable Resolver - Error Handling

**Files:**
- Modify: `tests/unit/test_config_resolver.py`

**Step 1: Write the failing test for missing required variables**

Add to `tests/unit/test_config_resolver.py`:

```python
    def test_raises_error_for_missing_required_var(self):
        """${VAR} without default raises ConfigResolverError."""
        config = {"api_key": "${MISSING_REQUIRED_VAR}"}

        with pytest.raises(ConfigResolverError) as exc_info:
            resolve_env_vars(config)

        assert "MISSING_REQUIRED_VAR" in str(exc_info.value)
        assert "not set" in str(exc_info.value)
```

**Step 2: Run test to verify it passes (already implemented)**

Run: `uv run pytest tests/unit/test_config_resolver.py -v`
Expected: PASS (6 tests)

**Step 3: Commit**

```bash
git add tests/unit/test_config_resolver.py
git commit -m "test: add test for missing required env var error"
```

---

## Task 4: Environment Variable Resolver - Nested Structures

**Files:**
- Modify: `tests/unit/test_config_resolver.py`

**Step 1: Write tests for nested dicts and lists**

Add to `tests/unit/test_config_resolver.py`:

```python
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
```

**Step 2: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config_resolver.py -v`
Expected: PASS (9 tests)

**Step 3: Commit**

```bash
git add tests/unit/test_config_resolver.py
git commit -m "test: add tests for nested structures and type preservation"
```

---

## Task 5: Environment Variable Resolver - Multiple Variables in String

**Files:**
- Modify: `tests/unit/test_config_resolver.py`

**Step 1: Write test for multiple variables in one string**

Add to `tests/unit/test_config_resolver.py`:

```python
    def test_resolves_multiple_vars_in_string(self, monkeypatch):
        """Multiple ${VAR} in one string are all resolved."""
        monkeypatch.setenv("PROTO", "https")
        monkeypatch.setenv("HOST", "api.example.com")

        config = {"url": "${PROTO}://${HOST}/v1"}
        result = resolve_env_vars(config)

        assert result == {"url": "https://api.example.com/v1"}
```

**Step 2: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config_resolver.py -v`
Expected: PASS (10 tests)

**Step 3: Commit**

```bash
git add tests/unit/test_config_resolver.py
git commit -m "test: add test for multiple env vars in single string"
```

---

## Task 6: Integrate Resolver into Config Loading

**Files:**
- Modify: `src/log_monitor/config.py:185-234`
- Modify: `tests/unit/test_config.py` (create if doesn't exist)

**Step 1: Write integration test**

Create or add to `tests/unit/test_config.py`:

```python
# tests/unit/test_config.py
"""Tests for config module."""

import pytest
from pathlib import Path
from log_monitor.config import load_config, ConfigError


class TestLoadConfigEnvVars:
    """Tests for environment variable resolution in config loading."""

    def test_resolves_env_vars_in_yaml(self, tmp_path, monkeypatch):
        """Environment variables in YAML are resolved."""
        # Set up env
        monkeypatch.setenv("TEST_API_KEY", "sk-test-key-123")

        # Create config with env var
        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: "${TEST_API_KEY}"
  model: "${LLM_MODEL:-gpt-4o-mini}"
""")

        # Create empty .env (API key comes from env)
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.llm.api_key == "sk-test-key-123"
        assert config.llm.model == "gpt-4o-mini"

    def test_env_file_vars_available_for_substitution(self, tmp_path, monkeypatch):
        """Variables from .env file can be used in ${} syntax."""
        # Clear any existing env var
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)

        # Create .env with API key
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-from-env-file\nCUSTOM_MODEL=gpt-4")

        # Create config using env vars
        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: "${OPENAI_API_KEY}"
  model: "${CUSTOM_MODEL}"
""")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.llm.api_key == "sk-from-env-file"
        assert config.llm.model == "gpt-4"
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestLoadConfigEnvVars -v`
Expected: FAIL (env vars not resolved yet)

**Step 3: Modify config.py to use resolver**

Modify `src/log_monitor/config.py`:

Add import at top:
```python
from log_monitor.config_resolver import resolve_env_vars
```

Modify `load_config()` function (around line 185-234):

```python
def load_config(
    config_path: Path | None = None,
    env_path: Path | None = None,
) -> Config:
    """Load configuration from YAML and environment files.

    Args:
        config_path: Path to config.yaml. Defaults to ./config.yaml.
        env_path: Path to .env file. Defaults to ./.env.

    Returns:
        Validated Config object.

    Raises:
        ConfigError: If configuration is invalid.
    """
    # Determine paths
    if config_path is None:
        config_path = Path("config.yaml")
    if env_path is None:
        env_path = Path(".env")

    # Load environment variables from .env file
    env_vars = dotenv_values(env_path) if env_path.exists() else {}

    # Build combined environment: OS env + .env file (file takes precedence)
    import os
    combined_env = dict(os.environ)
    combined_env.update(env_vars)

    # Load YAML config
    data: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path) as f:
            loaded = yaml.safe_load(f)
            if loaded:
                data = loaded

    # Resolve environment variables in config
    try:
        data = resolve_env_vars(data, combined_env)
    except Exception as e:
        raise ConfigError(f"Failed to resolve environment variables: {e}")

    # Get API key - check resolved config first, then env
    api_key = data.get("llm", {}).get("api_key", "") or combined_env.get("OPENAI_API_KEY", "")

    # Validate API key
    if not api_key:
        raise ConfigError("OPENAI_API_KEY is required. Set it in .env file, environment, or config.yaml.")

    # Build config (pass api_key explicitly for backward compatibility)
    config = _build_config(data, api_key)

    # Validate log level
    if config.filters.min_level.upper() not in VALID_LOG_LEVELS:
        raise ConfigError(
            f"Invalid min_level '{config.filters.min_level}'. "
            f"Must be one of: {', '.join(sorted(VALID_LOG_LEVELS))}"
        )

    return config
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestLoadConfigEnvVars -v`
Expected: PASS (2 tests)

**Step 5: Run all config tests**

Run: `uv run pytest tests/unit/test_config.py -v`
Expected: All PASS

**Step 6: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat: integrate env var resolver into config loading"
```

---

## Task 7: Sample Config File Setup

**Files:**
- Rename: `config.yaml` → `config.sample.yaml`
- Modify: `.gitignore`
- Modify: `src/log_monitor/config.py`

**Step 1: Write test for sample config fallback**

Add to `tests/unit/test_config.py`:

```python
class TestSampleConfigFallback:
    """Tests for sample config fallback behavior."""

    def test_falls_back_to_sample_config(self, tmp_path, monkeypatch, caplog):
        """Uses config.sample.yaml when config.yaml doesn't exist."""
        import logging
        caplog.set_level(logging.WARNING)

        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        # Create only sample config
        sample_config = tmp_path / "config.sample.yaml"
        sample_config.write_text("""
llm:
  model: gpt-4o-mini
""")

        # No config.yaml exists
        config_path = tmp_path / "config.yaml"
        env_file = tmp_path / ".env"
        env_file.write_text("")

        # Change to tmp_path so relative paths work
        monkeypatch.chdir(tmp_path)

        config = load_config(config_path=config_path, env_path=env_file)

        assert config.llm.model == "gpt-4o-mini"
        assert "config.sample.yaml" in caplog.text or "sample" in caplog.text.lower()
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestSampleConfigFallback -v`
Expected: FAIL

**Step 3: Modify config.py for sample fallback**

Update the config loading section in `load_config()`:

```python
def load_config(
    config_path: Path | None = None,
    env_path: Path | None = None,
) -> Config:
    """Load configuration from YAML and environment files.

    Args:
        config_path: Path to config.yaml. Defaults to ./config.yaml.
        env_path: Path to .env file. Defaults to ./.env.

    Returns:
        Validated Config object.

    Raises:
        ConfigError: If configuration is invalid.
    """
    import logging
    logger = logging.getLogger(__name__)

    # Determine paths
    if config_path is None:
        config_path = Path("config.yaml")
    if env_path is None:
        env_path = Path(".env")

    # Load environment variables from .env file
    env_vars = dotenv_values(env_path) if env_path.exists() else {}

    # Build combined environment: OS env + .env file (file takes precedence)
    import os
    combined_env = dict(os.environ)
    combined_env.update(env_vars)

    # Load YAML config - fall back to sample if main config doesn't exist
    data: dict[str, Any] = {}
    actual_config_path = config_path

    if config_path.exists():
        actual_config_path = config_path
    else:
        # Try sample config as fallback
        sample_path = config_path.with_suffix(".sample.yaml")
        if not sample_path.exists():
            sample_path = config_path.parent / "config.sample.yaml"

        if sample_path.exists():
            logger.warning(
                "Config file '%s' not found, using sample config '%s'. "
                "Copy it to create your own config.",
                config_path,
                sample_path,
            )
            actual_config_path = sample_path

    if actual_config_path.exists():
        with open(actual_config_path) as f:
            loaded = yaml.safe_load(f)
            if loaded:
                data = loaded

    # Resolve environment variables in config
    try:
        data = resolve_env_vars(data, combined_env)
    except Exception as e:
        raise ConfigError(f"Failed to resolve environment variables: {e}")

    # Get API key - check resolved config first, then env
    api_key = data.get("llm", {}).get("api_key", "") or combined_env.get("OPENAI_API_KEY", "")

    # Validate API key
    if not api_key:
        raise ConfigError("OPENAI_API_KEY is required. Set it in .env file, environment, or config.yaml.")

    # Build config
    config = _build_config(data, api_key)

    # Validate log level
    if config.filters.min_level.upper() not in VALID_LOG_LEVELS:
        raise ConfigError(
            f"Invalid min_level '{config.filters.min_level}'. "
            f"Must be one of: {', '.join(sorted(VALID_LOG_LEVELS))}"
        )

    return config
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestSampleConfigFallback -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat: add fallback to config.sample.yaml"
```

---

## Task 8: Rename Config Files and Update Gitignore

**Files:**
- Rename: `config.yaml` → `config.sample.yaml`
- Modify: `.gitignore`

**Step 1: Rename config file**

```bash
mv config.yaml config.sample.yaml
```

**Step 2: Update config.sample.yaml to use env vars**

Modify `config.sample.yaml` to use environment variable syntax:

```yaml
# Log Monitor Configuration
# Copy this file to config.yaml and customize for your environment.
# Environment variables can be used with ${VAR} or ${VAR:-default} syntax.

# Docker source settings
docker:
  containers:
    include: []      # Empty = monitor all containers
    exclude: []      # Container names/IDs to skip (e.g., ["watchtower", "portainer"])

# Log filtering
filters:
  min_level: WARN    # Minimum level: DEBUG, INFO, WARN, ERROR
  exclude_patterns:  # Regex patterns to exclude
    - "health.?check"
    - "heartbeat"
    - "GET /health"
  importance_keywords:  # Keywords that indicate importance when log level is unknown
    # Error indicators
    - "error"
    - "err"
    - "failure"
    - "failed"
    - "fail"
    - "exception"
    - "panic"
    - "fatal"
    - "critical"
    - "crash"
    - "crashed"
    - "abort"
    - "aborted"
    # Warning indicators
    - "warning"
    - "warn"
    - "issue"
    - "problem"
    # Security/access indicators
    - "denied"
    - "unauthorized"
    - "forbidden"
    - "invalid"
    - "refused"
    - "rejected"
    # Resource issues
    - "timeout"
    - "timed out"
    - "unreachable"
    - "unavailable"
    - "exhausted"
    - "overflow"
    - "out of memory"
    - "oom"
    - "disk full"
    # Connection issues
    - "disconnected"
    - "connection lost"
    - "connection refused"
    - "connection reset"
    - "broken pipe"

# Processing settings
processing:
  episode:
    time_gap_minutes: 5        # Start new episode after N minutes gap
    max_events_per_episode: 100
  chunking:
    max_tokens_per_chunk: 6000  # Leave room for prompt overhead
    overlap_events: 2           # Events to overlap between chunks
  deduplication:
    enabled: true               # Group duplicate episodes to reduce LLM calls
    min_occurrences: 2          # Minimum occurrences to group (below this stays separate)

# LLM settings
llm:
  provider: openai
  api_key: "${OPENAI_API_KEY}"  # Set in .env file or environment
  model: "${LLM_MODEL:-gpt-4o-mini}"
  temperature: 0.3
  max_chunk_summary_tokens: 500
  max_daily_summary_tokens: 2000

# Output settings
output:
  directory: ./summaries
  filename_format: "{date}-homelab-summary.md"
```

**Step 3: Add config.yaml to .gitignore**

Add to `.gitignore`:

```
# Local config (use config.sample.yaml as template)
config.yaml
```

**Step 4: Run all tests to ensure nothing broke**

Run: `uv run pytest -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add config.sample.yaml .gitignore
git rm --cached config.yaml 2>/dev/null || true
git commit -m "feat: rename config to sample, add config.yaml to gitignore"
```

---

## Task 9: Update Documentation

**Files:**
- Modify: `CLAUDE.md`
- Modify: `README.md` (if exists)

**Step 1: Update CLAUDE.md**

Add to the Configuration section in `CLAUDE.md`:

```markdown
## Environment Variables in Config

The config system supports environment variable substitution:

- `${VAR}` - Required variable, errors if not set
- `${VAR:-default}` - Optional variable with default value

Example:
```yaml
llm:
  api_key: "${OPENAI_API_KEY}"
  model: "${LLM_MODEL:-gpt-4o-mini}"
```

Variables are resolved from:
1. OS environment variables
2. `.env` file (takes precedence)

## Sample Config

- `config.sample.yaml` - Template config (checked into git)
- `config.yaml` - Your local config (gitignored)

To get started:
```bash
cp config.sample.yaml config.yaml
# Edit config.yaml with your settings
```
```

**Step 2: Commit documentation**

```bash
git add CLAUDE.md README.md
git commit -m "docs: document env var substitution and sample config"
```

---

## Summary

**Phase 1 Complete!** Created:
- `src/log_monitor/config_resolver.py` - Environment variable resolution
- `tests/unit/test_config_resolver.py` - Resolver tests
- `tests/unit/test_config.py` - Config integration tests
- `config.sample.yaml` - Template configuration
- Updated `.gitignore` and documentation

**Total commits:** 9
