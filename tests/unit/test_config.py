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


class TestLoadConfigEnvVars:
    """Tests for environment variable resolution in config loading."""

    def test_resolves_env_vars_in_yaml(self, tmp_path: Path, monkeypatch) -> None:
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

    def test_env_file_vars_available_for_substitution(self, tmp_path: Path, monkeypatch) -> None:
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


class TestSampleConfigFallback:
    """Tests for sample config fallback behavior."""

    def test_falls_back_to_sample_config(self, tmp_path: Path, monkeypatch, caplog) -> None:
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


class TestOutputFormatConfig:
    """Tests for output format configuration."""

    def test_default_format_is_markdown(self, tmp_path, monkeypatch):
        """Default output format is markdown."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.output.format == "markdown"

    def test_json_format_configurable(self, tmp_path, monkeypatch):
        """Output format can be set to json."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
output:
  format: json
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.output.format == "json"


class TestFileSourceConfig:
    """Tests for file source configuration."""

    def test_files_config_default_disabled(self, tmp_path, monkeypatch):
        """Files source is disabled by default."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.files.enabled is False
        assert config.files.sources == []

    def test_files_config_with_sources(self, tmp_path, monkeypatch):
        """Files config parses sources correctly."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
files:
  enabled: true
  sources:
    - name: nginx-logs
      path: "/var/log/nginx/*.log"
      exclude:
        - "*access*"
    - name: app-logs
      path: "/var/log/myapp/**/*.log"
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.files.enabled is True
        assert len(config.files.sources) == 2
        assert config.files.sources[0].name == "nginx-logs"
        assert config.files.sources[0].path == "/var/log/nginx/*.log"
        assert config.files.sources[0].exclude == ["*access*"]
        assert config.files.sources[1].name == "app-logs"
        assert config.files.sources[1].exclude == []


class TestSystemLogsConfig:
    """Tests for system logs configuration."""

    def test_system_logs_default_disabled(self, tmp_path, monkeypatch):
        """System logs are disabled by default."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.system_logs.journald.enabled is False
        assert config.system_logs.auth.enabled is False
        assert config.system_logs.cron.enabled is False
        assert config.system_logs.kernel.enabled is False

    def test_system_logs_journald_config(self, tmp_path, monkeypatch):
        """Journald config parses correctly."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
system_logs:
  journald:
    enabled: true
    units:
      - nginx
      - docker
      - ssh
    priority: warning
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.system_logs.journald.enabled is True
        assert config.system_logs.journald.units == ["nginx", "docker", "ssh"]
        assert config.system_logs.journald.priority == "warning"

    def test_system_logs_individual_sources(self, tmp_path, monkeypatch):
        """Individual system log sources can be enabled."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
system_logs:
  auth:
    enabled: true
  cron:
    enabled: true
  kernel:
    enabled: false
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.system_logs.auth.enabled is True
        assert config.system_logs.cron.enabled is True
        assert config.system_logs.kernel.enabled is False


class TestEmailConfig:
    """Tests for email configuration."""

    def test_email_disabled_by_default(self, tmp_path, monkeypatch):
        """Email is disabled by default."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.email.enabled is False

    def test_email_smtp_config(self, tmp_path, monkeypatch):
        """Email SMTP config parses correctly."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        monkeypatch.setenv("SMTP_USER", "user@gmail.com")
        monkeypatch.setenv("SMTP_PASSWORD", "app-password")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
email:
  enabled: true
  smtp:
    host: smtp.gmail.com
    port: 587
    tls: starttls
    username: "${SMTP_USER}"
    password: "${SMTP_PASSWORD}"
  from: "homelab@example.com"
  to:
    - "admin@example.com"
    - "oncall@example.com"
  subject_format: "Log Summary - {date}"
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.email.enabled is True
        assert config.email.smtp.host == "smtp.gmail.com"
        assert config.email.smtp.port == 587
        assert config.email.smtp.tls == "starttls"
        assert config.email.smtp.username == "user@gmail.com"
        assert config.email.smtp.password == "app-password"
        assert config.email.from_addr == "homelab@example.com"
        assert config.email.to == ["admin@example.com", "oncall@example.com"]
        assert config.email.subject_format == "Log Summary - {date}"
