"""Tests for configuration loading."""

from pathlib import Path

import pytest

from log_monitor.config import ConfigError, load_config


class TestConfigLoading:
    """Test configuration loading from files."""

    def test_load_config_from_yaml(self, tmp_path: Path) -> None:
        """Config loads settings from YAML file."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            """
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
"""
        )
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
        assert config.processing.deduplication.enabled is True
        assert config.processing.deduplication.min_occurrences == 2

    def test_load_config_with_deduplication_settings(self, tmp_path: Path) -> None:
        """Config loads deduplication settings from YAML."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            """
processing:
  deduplication:
    enabled: false
    min_occurrences: 5
"""
        )
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.processing.deduplication.enabled is False
        assert config.processing.deduplication.min_occurrences == 5


class TestDeduplicationConfig:
    """Test deduplication configuration."""

    def test_default_values(self) -> None:
        """Deduplication has sensible defaults."""
        from log_monitor.config import DeduplicationConfig

        config = DeduplicationConfig()

        assert config.enabled is True
        assert config.min_occurrences == 2

    def test_custom_values(self) -> None:
        """Can customize deduplication settings."""
        from log_monitor.config import DeduplicationConfig

        config = DeduplicationConfig(enabled=False, min_occurrences=5)

        assert config.enabled is False
        assert config.min_occurrences == 5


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
