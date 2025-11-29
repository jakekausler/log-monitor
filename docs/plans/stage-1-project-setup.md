# Stage 1: Project Setup

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Initialize the repository with uv, dependencies, configuration system, and basic project structure.

**Success Criteria:** `uv sync` works, config loads from .env + config.yaml, tests pass.

---

## Task 1.1: Initialize Git Repository

**Files:**
- Create: `.gitignore`

**Step 1: Initialize git**

```bash
git init
```

**Step 2: Create .gitignore**

```gitignore
# Python
__pycache__/
*.py[cod]
*$py.class
*.so
.Python
build/
develop-eggs/
dist/
downloads/
eggs/
.eggs/
lib/
lib64/
parts/
sdist/
var/
wheels/
*.egg-info/
.installed.cfg
*.egg

# Virtual environments
.venv/
venv/
ENV/

# uv
.python-version

# IDE
.idea/
.vscode/
*.swp
*.swo

# Testing
.pytest_cache/
.coverage
htmlcov/
.tox/
.nox/

# Type checking
.mypy_cache/

# Secrets
.env

# Output
summaries/
*.log
```

**Step 3: Commit**

```bash
git add .gitignore
git commit -m "chore: initialize git with .gitignore"
```

---

## Task 1.2: Initialize uv Project

**Files:**
- Create: `pyproject.toml`

**Step 1: Create pyproject.toml**

```toml
[project]
name = "log-monitor"
version = "0.1.0"
description = "Homelab log monitoring with LLM-powered summaries"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "click>=8.1.0",
    "python-dotenv>=1.0.0",
    "pyyaml>=6.0",
    "docker>=7.0.0",
    "openai>=1.0.0",
    "tiktoken>=0.5.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "pytest-mock>=3.12.0",
    "black>=24.0.0",
    "ruff>=0.1.0",
    "mypy>=1.8.0",
    "types-PyYAML>=6.0.0",
]

[project.scripts]
log-monitor = "log_monitor.cli:cli"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/log_monitor"]

[tool.black]
line-length = 100
target-version = ["py311"]

[tool.ruff]
line-length = 100
target-version = "py311"
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.11"
strict = true
warn_return_any = true
warn_unused_ignores = true

[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]
python_functions = ["test_*"]
addopts = "-v --tb=short"
```

**Step 2: Create source directory structure**

```bash
mkdir -p src/log_monitor
touch src/log_monitor/__init__.py
```

**Step 3: Create __init__.py**

Write to `src/log_monitor/__init__.py`:

```python
"""Log Monitor - Homelab log monitoring with LLM-powered summaries."""

__version__ = "0.1.0"
```

**Step 4: Install dependencies with uv**

```bash
uv sync
```

Expected: Creates `.venv/` and `uv.lock`

**Step 5: Verify installation**

```bash
uv run python -c "import log_monitor; print(log_monitor.__version__)"
```

Expected: `0.1.0`

**Step 6: Commit**

```bash
git add pyproject.toml uv.lock src/
git commit -m "chore: initialize uv project with dependencies"
```

---

## Task 1.3: Create Environment Configuration

**Files:**
- Create: `.env.example`
- Create: `config.yaml`

**Step 1: Create .env.example**

```bash
# Required: OpenAI API key for log summarization
OPENAI_API_KEY=sk-your-api-key-here

# Optional: Override config file location
# LOG_MONITOR_CONFIG=./config.yaml
```

**Step 2: Create config.yaml**

```yaml
# Log Monitor Configuration

# Docker source settings
docker:
  containers:
    include: []      # Empty = monitor all containers
    exclude: []      # Container names/IDs to skip (e.g., ["watchtower", "portainer"])

# Log filtering
filters:
  min_level: INFO    # Minimum level: DEBUG, INFO, WARN, ERROR
  exclude_patterns:  # Regex patterns to exclude
    - "health.?check"
    - "heartbeat"
    - "GET /health"

# Processing settings
processing:
  episode:
    time_gap_minutes: 5        # Start new episode after N minutes gap
    max_events_per_episode: 100
  chunking:
    max_tokens_per_chunk: 6000  # Leave room for prompt overhead
    overlap_events: 2           # Events to overlap between chunks

# LLM settings
llm:
  provider: openai
  model: gpt-4o-mini
  temperature: 0.3
  max_chunk_summary_tokens: 500
  max_daily_summary_tokens: 2000

# Output settings
output:
  directory: ./summaries
  filename_format: "{date}-homelab-summary.md"
```

**Step 3: Create summaries directory**

```bash
mkdir -p summaries
touch summaries/.gitkeep
```

**Step 4: Commit**

```bash
git add .env.example config.yaml summaries/.gitkeep
git commit -m "chore: add configuration templates"
```

---

## Task 1.4: Implement Config Loading

**Files:**
- Create: `src/log_monitor/config.py`
- Create: `tests/unit/test_config.py`

**Step 1: Create tests directory**

```bash
mkdir -p tests/unit tests/integration tests/fixtures
touch tests/__init__.py tests/unit/__init__.py tests/integration/__init__.py
```

**Step 2: Write the failing test**

Write to `tests/unit/test_config.py`:

```python
"""Tests for configuration loading."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from log_monitor.config import Config, load_config, ConfigError


class TestConfigLoading:
    """Test configuration loading from files."""

    def test_load_config_from_yaml(self, tmp_path: Path) -> None:
        """Config loads settings from YAML file."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
docker:
  containers:
    include: []
    exclude: ["watchtower"]
filters:
  min_level: WARN
llm:
  model: gpt-4o
output:
  directory: ./output
""")
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test-key")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.docker.containers.exclude == ["watchtower"]
        assert config.filters.min_level == "WARN"
        assert config.llm.model == "gpt-4o"
        assert config.llm.api_key == "sk-test-key"

    def test_load_config_missing_api_key_raises(self, tmp_path: Path) -> None:
        """Config raises error when API key is missing."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  model: gpt-4o-mini")
        env_file = tmp_path / ".env"
        env_file.write_text("")  # No API key

        with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
            load_config(config_path=config_file, env_path=env_file)

    def test_load_config_uses_defaults(self, tmp_path: Path) -> None:
        """Config uses sensible defaults for missing values."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("")  # Empty config
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.docker.containers.include == []
        assert config.filters.min_level == "INFO"
        assert config.processing.episode.time_gap_minutes == 5
        assert config.llm.model == "gpt-4o-mini"


class TestConfigValidation:
    """Test configuration validation."""

    def test_invalid_log_level_raises(self, tmp_path: Path) -> None:
        """Config raises error for invalid log level."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("filters:\n  min_level: INVALID")
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")

        with pytest.raises(ConfigError, match="min_level"):
            load_config(config_path=config_file, env_path=env_file)
```

**Step 3: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_config.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'log_monitor.config'`

**Step 4: Write config implementation**

Write to `src/log_monitor/config.py`:

```python
"""Configuration loading and validation."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values


class ConfigError(Exception):
    """Configuration error."""

    pass


@dataclass
class ContainersConfig:
    """Docker container filter configuration."""

    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)


@dataclass
class DockerConfig:
    """Docker source configuration."""

    containers: ContainersConfig = field(default_factory=ContainersConfig)


@dataclass
class FiltersConfig:
    """Log filtering configuration."""

    min_level: str = "INFO"
    exclude_patterns: list[str] = field(default_factory=list)


@dataclass
class EpisodeConfig:
    """Episode grouping configuration."""

    time_gap_minutes: int = 5
    max_events_per_episode: int = 100


@dataclass
class ChunkingConfig:
    """Chunking configuration."""

    max_tokens_per_chunk: int = 6000
    overlap_events: int = 2


@dataclass
class ProcessingConfig:
    """Processing configuration."""

    episode: EpisodeConfig = field(default_factory=EpisodeConfig)
    chunking: ChunkingConfig = field(default_factory=ChunkingConfig)


@dataclass
class LLMConfig:
    """LLM configuration."""

    provider: str = "openai"
    model: str = "gpt-4o-mini"
    temperature: float = 0.3
    max_chunk_summary_tokens: int = 500
    max_daily_summary_tokens: int = 2000
    api_key: str = ""


@dataclass
class OutputConfig:
    """Output configuration."""

    directory: str = "./summaries"
    filename_format: str = "{date}-homelab-summary.md"


@dataclass
class Config:
    """Main configuration object."""

    docker: DockerConfig = field(default_factory=DockerConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    output: OutputConfig = field(default_factory=OutputConfig)


VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARN", "WARNING", "ERROR"}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Deep merge two dictionaries."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _build_config(data: dict[str, Any], api_key: str) -> Config:
    """Build Config object from dictionary."""
    # Docker config
    docker_data = data.get("docker", {})
    containers_data = docker_data.get("containers", {})
    containers = ContainersConfig(
        include=containers_data.get("include", []),
        exclude=containers_data.get("exclude", []),
    )
    docker = DockerConfig(containers=containers)

    # Filters config
    filters_data = data.get("filters", {})
    filters = FiltersConfig(
        min_level=filters_data.get("min_level", "INFO"),
        exclude_patterns=filters_data.get("exclude_patterns", []),
    )

    # Processing config
    processing_data = data.get("processing", {})
    episode_data = processing_data.get("episode", {})
    episode = EpisodeConfig(
        time_gap_minutes=episode_data.get("time_gap_minutes", 5),
        max_events_per_episode=episode_data.get("max_events_per_episode", 100),
    )
    chunking_data = processing_data.get("chunking", {})
    chunking = ChunkingConfig(
        max_tokens_per_chunk=chunking_data.get("max_tokens_per_chunk", 6000),
        overlap_events=chunking_data.get("overlap_events", 2),
    )
    processing = ProcessingConfig(episode=episode, chunking=chunking)

    # LLM config
    llm_data = data.get("llm", {})
    llm = LLMConfig(
        provider=llm_data.get("provider", "openai"),
        model=llm_data.get("model", "gpt-4o-mini"),
        temperature=llm_data.get("temperature", 0.3),
        max_chunk_summary_tokens=llm_data.get("max_chunk_summary_tokens", 500),
        max_daily_summary_tokens=llm_data.get("max_daily_summary_tokens", 2000),
        api_key=api_key,
    )

    # Output config
    output_data = data.get("output", {})
    output = OutputConfig(
        directory=output_data.get("directory", "./summaries"),
        filename_format=output_data.get("filename_format", "{date}-homelab-summary.md"),
    )

    return Config(
        docker=docker,
        filters=filters,
        processing=processing,
        llm=llm,
        output=output,
    )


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

    # Load environment variables
    env_vars = dotenv_values(env_path) if env_path.exists() else {}
    api_key = env_vars.get("OPENAI_API_KEY", "")

    # Load YAML config
    data: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path) as f:
            loaded = yaml.safe_load(f)
            if loaded:
                data = loaded

    # Validate API key
    if not api_key:
        raise ConfigError(
            "OPENAI_API_KEY is required. Set it in .env file or environment."
        )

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

**Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_config.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/config.py tests/
git commit -m "feat: add configuration loading with validation"
```

---

## Task 1.5: Create conftest.py with Fixtures

**Files:**
- Create: `tests/conftest.py`

**Step 1: Write conftest.py**

```python
"""Pytest fixtures for log-monitor tests."""

from pathlib import Path

import pytest

from log_monitor.config import Config, load_config


@pytest.fixture
def sample_config(tmp_path: Path) -> Config:
    """Create a sample configuration for testing."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
docker:
  containers:
    include: []
    exclude: []
filters:
  min_level: INFO
  exclude_patterns: []
processing:
  episode:
    time_gap_minutes: 5
    max_events_per_episode: 100
  chunking:
    max_tokens_per_chunk: 6000
    overlap_events: 2
llm:
  provider: openai
  model: gpt-4o-mini
  temperature: 0.3
output:
  directory: ./summaries
""")
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=sk-test-key-for-testing")

    return load_config(config_path=config_file, env_path=env_file)


@pytest.fixture
def sample_log_lines() -> list[str]:
    """Sample Docker log lines for testing."""
    return [
        "2025-11-29T10:00:00.000000000Z INFO Starting application",
        "2025-11-29T10:00:01.000000000Z DEBUG Loading configuration",
        "2025-11-29T10:00:02.000000000Z INFO Server listening on port 8080",
        "2025-11-29T10:00:05.000000000Z WARN High memory usage detected",
        "2025-11-29T10:00:10.000000000Z ERROR Connection failed",
        "  at connectToDatabase (db.js:42)",
        "  at init (server.js:15)",
        "2025-11-29T10:00:11.000000000Z INFO Retrying connection...",
        "2025-11-29T10:00:12.000000000Z INFO Connection established",
    ]
```

**Step 2: Verify tests still pass**

```bash
uv run pytest tests/unit/test_config.py -v
```

Expected: All tests PASS

**Step 3: Commit**

```bash
git add tests/conftest.py
git commit -m "test: add pytest fixtures for common test data"
```

---

## Task 1.6: Add Development Tools Configuration

**Files:**
- Modify: `pyproject.toml` (already has tool configs)

**Step 1: Run formatters and linters**

```bash
uv run black src/ tests/
uv run ruff check src/ tests/ --fix
uv run mypy src/
```

**Step 2: Fix any issues found**

Address any formatting or type errors.

**Step 3: Commit any fixes**

```bash
git add -A
git commit -m "style: apply black formatting and fix linting issues"
```

---

## Stage 1 Complete Checklist

- [ ] Git initialized with .gitignore
- [ ] pyproject.toml with all dependencies
- [ ] uv sync creates working environment
- [ ] .env.example and config.yaml templates exist
- [ ] Config loading works with tests
- [ ] conftest.py provides test fixtures
- [ ] Formatters and linters pass

**Next:** Proceed to [Stage 2: Data Models & Log Source](stage-2-models-and-source.md)
