"""Tests for CLI."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from click.testing import CliRunner

from log_monitor.cli import cli, parse_datetime, parse_time_window


class TestTimeWindowParsing:
    """Test time window parsing."""

    def test_parse_datetime_iso(self) -> None:
        """Parses ISO format."""
        result = parse_datetime("2025-11-29T10:00:00Z")
        assert result.year == 2025
        assert result.month == 11
        assert result.day == 29
        assert result.hour == 10

    def test_parse_datetime_date_only(self) -> None:
        """Parses date-only format."""
        result = parse_datetime("2025-11-29")
        assert result.year == 2025
        assert result.month == 11
        assert result.day == 29
        assert result.hour == 0

    def test_parse_datetime_with_time(self) -> None:
        """Parses date with time."""
        result = parse_datetime("2025-11-29 14:30")
        assert result.hour == 14
        assert result.minute == 30

    def test_parse_time_window_defaults(self) -> None:
        """Default time window is last 24 hours."""
        start, end = parse_time_window(None, None)

        # End should be approximately now
        now = datetime.now(UTC)
        assert abs((end - now).total_seconds()) < 5

        # Start should be 24 hours before end
        diff = end - start
        assert abs(diff.total_seconds() - 86400) < 5

    def test_parse_time_window_yesterday(self) -> None:
        """'yesterday' sets start to 24 hours before end."""
        start, end = parse_time_window("yesterday", None)

        diff = end - start
        assert abs(diff.total_seconds() - 86400) < 5


class TestCLICommands:
    """Test CLI commands."""

    @pytest.fixture
    def runner(self) -> CliRunner:
        """Create CLI runner."""
        return CliRunner()

    def test_help(self, runner: CliRunner) -> None:
        """Shows help text."""
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "Homelab log monitoring" in result.output

    def test_config_validate_missing_env(self, runner: CliRunner, tmp_path: Path) -> None:
        """config validate fails with missing API key."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  model: gpt-4o-mini")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        result = runner.invoke(
            cli,
            [
                "config",
                "validate",
                "--config",
                str(config_file),
                "--env",
                str(env_file),
            ],
        )

        assert result.exit_code == 1
        assert "OPENAI_API_KEY" in result.output

    def test_config_validate_success(self, runner: CliRunner, tmp_path: Path) -> None:
        """config validate succeeds with valid config."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  model: gpt-4o-mini")
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")

        result = runner.invoke(
            cli,
            [
                "config",
                "validate",
                "--config",
                str(config_file),
                "--env",
                str(env_file),
            ],
        )

        assert result.exit_code == 0
        assert "valid" in result.output.lower()

    def test_config_show(self, runner: CliRunner, tmp_path: Path) -> None:
        """config show displays configuration."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            """
llm:
  model: gpt-4o
filters:
  min_level: WARN
"""
        )
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")

        result = runner.invoke(
            cli,
            [
                "config",
                "show",
                "--config",
                str(config_file),
                "--env",
                str(env_file),
            ],
        )

        assert result.exit_code == 0
        assert "gpt-4o" in result.output
        assert "WARN" in result.output
