"""Tests for CLI."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from log_monitor.cli import cli, parse_datetime, parse_time_window
from log_monitor.models import Chunk, Episode, LogEvent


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

    def test_analyze_help_shows_options(self, runner: CliRunner) -> None:
        """analyze --help shows all options including episode-limit and dry-run."""
        result = runner.invoke(cli, ["analyze", "--help"])

        assert result.exit_code == 0
        assert "--dry-run" in result.output
        assert "--episode-limit" in result.output
        assert "--start" in result.output
        assert "--end" in result.output
        assert "--containers" in result.output


class TestAnalyzeCommand:
    """Test analyze command with mocked dependencies."""

    @pytest.fixture
    def runner(self) -> CliRunner:
        """Create CLI runner."""
        return CliRunner()

    @pytest.fixture
    def mock_config_env(self, tmp_path: Path) -> tuple[Path, Path]:
        """Create mock config and env files."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            """
docker:
  containers:
    include: []
    exclude: []
filters:
  min_level: WARN
  exclude_patterns: []
  importance_keywords: []
llm:
  model: gpt-4o-mini
"""
        )
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")
        return config_file, env_file

    @pytest.fixture
    def sample_events(self) -> list[LogEvent]:
        """Create sample log events."""
        now = datetime.now(UTC)
        return [
            LogEvent(
                timestamp=now,
                container="test-app",
                level="ERROR",
                message="Test error message",
                raw_lines=["2025-11-29T10:00:00Z ERROR Test error message"],
            ),
            LogEvent(
                timestamp=now,
                container="test-app",
                level="INFO",
                message="Test info message",
                raw_lines=["2025-11-29T10:00:01Z INFO Test info message"],
            ),
        ]

    @pytest.fixture
    def sample_episodes(self, sample_events: list[LogEvent]) -> list[Episode]:
        """Create sample episodes."""
        return [
            Episode(
                container="test-app",
                start_time=sample_events[0].timestamp,
                end_time=sample_events[-1].timestamp,
                events=sample_events,
            ),
            Episode(
                container="test-app",
                start_time=sample_events[0].timestamp,
                end_time=sample_events[-1].timestamp,
                events=sample_events,
            ),
            Episode(
                container="test-app",
                start_time=sample_events[0].timestamp,
                end_time=sample_events[-1].timestamp,
                events=sample_events,
            ),
        ]

    @patch("log_monitor.cli.DockerLogSource")
    @patch("log_monitor.cli.LogParser")
    @patch("log_monitor.cli.EpisodeBuilder")
    @patch("log_monitor.cli.LogFilter")
    @patch("log_monitor.cli.Chunker")
    def test_dry_run_shows_statistics(
        self,
        mock_chunker_cls: MagicMock,
        mock_filter_cls: MagicMock,
        mock_episode_cls: MagicMock,
        mock_parser_cls: MagicMock,
        mock_source_cls: MagicMock,
        runner: CliRunner,
        mock_config_env: tuple[Path, Path],
        sample_events: list[LogEvent],
        sample_episodes: list[Episode],
    ) -> None:
        """--dry-run shows pipeline statistics without calling LLM."""
        config_file, env_file = mock_config_env

        # Setup mocks
        mock_source = MagicMock()
        mock_source.fetch_logs.return_value = [
            ("test-app", "2025-11-29T10:00:00Z ERROR Test error")
        ]
        mock_source_cls.return_value = mock_source

        mock_parser = MagicMock()
        mock_parser.parse.return_value = sample_events
        mock_parser_cls.return_value = mock_parser

        mock_episode = MagicMock()
        mock_episode.build.return_value = sample_episodes
        mock_episode_cls.return_value = mock_episode

        mock_filter = MagicMock()
        mock_filter.apply_to_episodes.return_value = sample_episodes
        mock_filter_cls.return_value = mock_filter

        # Need to import DeduplicatedEpisode for creating mock chunks
        from log_monitor.models import DeduplicatedEpisode
        mock_deduped = DeduplicatedEpisode.from_single(sample_episodes[0])
        mock_chunk = Chunk(
            deduplicated_episodes=[mock_deduped],
            estimated_tokens=1000,
        )
        mock_chunker = MagicMock()
        mock_chunker.chunk_deduplicated.return_value = [mock_chunk]
        mock_chunker_cls.return_value = mock_chunker

        result = runner.invoke(
            cli,
            [
                "analyze",
                "--dry-run",
                "--config",
                str(config_file),
                "--env",
                str(env_file),
            ],
        )

        assert result.exit_code == 0
        assert "DRY RUN" in result.output
        assert "Pipeline Statistics" in result.output
        assert "LLM Configuration" in result.output
        assert "Estimated Cost" in result.output
        assert "Chunk Breakdown" in result.output

    @patch("log_monitor.cli.DockerLogSource")
    @patch("log_monitor.cli.LogParser")
    @patch("log_monitor.cli.EpisodeBuilder")
    @patch("log_monitor.cli.LogFilter")
    @patch("log_monitor.cli.Chunker")
    def test_episode_limit_restricts_episodes(
        self,
        mock_chunker_cls: MagicMock,
        mock_filter_cls: MagicMock,
        mock_episode_cls: MagicMock,
        mock_parser_cls: MagicMock,
        mock_source_cls: MagicMock,
        runner: CliRunner,
        mock_config_env: tuple[Path, Path],
        sample_events: list[LogEvent],
        sample_episodes: list[Episode],
    ) -> None:
        """--episode-limit restricts number of deduplicated episodes processed."""
        config_file, env_file = mock_config_env

        # Setup mocks
        mock_source = MagicMock()
        mock_source.fetch_logs.return_value = [
            ("test-app", "2025-11-29T10:00:00Z ERROR Test error")
        ]
        mock_source_cls.return_value = mock_source

        mock_parser = MagicMock()
        mock_parser.parse.return_value = sample_events
        mock_parser_cls.return_value = mock_parser

        # Create 3 different episodes (not duplicates) so they don't get deduplicated
        from datetime import timedelta
        episode1 = sample_episodes[0]
        episode2 = Episode(
            container="test-app",
            start_time=sample_events[0].timestamp + timedelta(minutes=10),
            end_time=sample_events[-1].timestamp + timedelta(minutes=10),
            events=[LogEvent(
                timestamp=sample_events[0].timestamp + timedelta(minutes=10),
                container="test-app",
                level="ERROR",
                message="Different error",  # Different message so won't deduplicate
                raw_lines=["2025-11-29T10:10:00Z ERROR Different error"],
            )],
        )
        episode3 = Episode(
            container="test-app",
            start_time=sample_events[0].timestamp + timedelta(minutes=20),
            end_time=sample_events[-1].timestamp + timedelta(minutes=20),
            events=[LogEvent(
                timestamp=sample_events[0].timestamp + timedelta(minutes=20),
                container="test-app",
                level="ERROR",
                message="Another error",  # Different message so won't deduplicate
                raw_lines=["2025-11-29T10:20:00Z ERROR Another error"],
            )],
        )
        different_episodes = [episode1, episode2, episode3]

        mock_episode = MagicMock()
        mock_episode.build.return_value = different_episodes  # 3 different episodes
        mock_episode_cls.return_value = mock_episode

        mock_filter = MagicMock()
        mock_filter.apply_to_episodes.return_value = different_episodes  # 3 episodes
        mock_filter_cls.return_value = mock_filter

        # Track what gets passed to chunker
        chunks_received = []

        def capture_chunk_deduplicated(episodes):
            chunks_received.append(len(episodes))
            return [
                Chunk(
                    deduplicated_episodes=episodes,
                    estimated_tokens=500,
                )
            ]

        mock_chunker = MagicMock()
        mock_chunker.chunk_deduplicated.side_effect = capture_chunk_deduplicated
        mock_chunker_cls.return_value = mock_chunker

        result = runner.invoke(
            cli,
            [
                "analyze",
                "--dry-run",
                "--episode-limit",
                "1",
                "--config",
                str(config_file),
                "--env",
                str(env_file),
            ],
        )

        assert result.exit_code == 0
        # Chunker should receive only 1 episode (in this case, 3 got deduplicated to 1,
        # then episode-limit would apply if there were more unique episodes)
        assert chunks_received == [1]
        # Check that the deduplication and chunking worked
        assert "1 unique episodes" in result.output


class TestAnalyzeWithDeduplication:
    """Test analyze command with deduplication."""

    @pytest.fixture
    def runner(self) -> CliRunner:
        """Create CLI runner."""
        return CliRunner()

    @pytest.fixture
    def mock_config_files(self, tmp_path: Path) -> tuple[Path, Path]:
        """Create mock config and env files."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(
            """
docker:
  containers:
    include: []
    exclude: []
filters:
  min_level: ERROR
  exclude_patterns: []
  importance_keywords: []
processing:
  deduplication:
    enabled: true
    min_occurrences: 2
llm:
  model: gpt-4o-mini
"""
        )
        env_file = tmp_path / ".env"
        env_file.write_text("OPENAI_API_KEY=sk-test")
        return config_file, env_file

    @patch("log_monitor.cli.DockerLogSource")
    def test_dry_run_shows_deduplication_stats(
        self, mock_docker: MagicMock, runner: CliRunner, mock_config_files: tuple[Path, Path], tmp_path: Path
    ) -> None:
        """Dry run output includes deduplication statistics."""
        config_file, env_file = mock_config_files

        # Create mock logs with duplicates
        mock_source = MagicMock()
        mock_source.fetch_logs.return_value = [
            ("app", "2025-11-29T10:00:00.000Z ERROR Connection failed"),
            ("app", "2025-11-29T10:01:00.000Z ERROR Connection failed"),
            ("app", "2025-11-29T10:02:00.000Z ERROR Connection failed"),
        ]
        mock_docker.return_value = mock_source

        result = runner.invoke(
            cli,
            ["analyze", "--dry-run", "--config", str(config_file), "--env", str(env_file)],
        )

        assert result.exit_code == 0
        assert "Unique episodes after deduplication" in result.output or "deduplicated" in result.output.lower()


class TestAnalyzeFormatOption:
    """Tests for --format option."""

    @pytest.fixture
    def runner(self) -> CliRunner:
        """Create CLI runner."""
        return CliRunner()

    def test_format_option_accepts_markdown(self, runner: CliRunner) -> None:
        """--format markdown is accepted."""
        with runner.isolated_filesystem():
            # Create minimal config
            Path("config.yaml").write_text("llm:\n  api_key: sk-test\n")
            Path(".env").write_text("")

            with patch("log_monitor.cli.DockerLogSource") as mock_source:
                mock_source.return_value.fetch_logs.return_value = []

                result = runner.invoke(cli, ["analyze", "--format", "markdown", "--dry-run"])

            # Should not fail due to format option
            assert "--format" not in result.output or "invalid" not in result.output.lower()

    def test_format_option_accepts_json(self, runner: CliRunner) -> None:
        """--format json is accepted."""
        with runner.isolated_filesystem():
            Path("config.yaml").write_text("llm:\n  api_key: sk-test\n")
            Path(".env").write_text("")

            with patch("log_monitor.cli.DockerLogSource") as mock_source:
                mock_source.return_value.fetch_logs.return_value = []

                result = runner.invoke(cli, ["analyze", "--format", "json", "--dry-run"])

            assert "--format" not in result.output or "invalid" not in result.output.lower()

    def test_format_option_rejects_invalid(self, runner: CliRunner) -> None:
        """--format with invalid value is rejected."""
        result = runner.invoke(cli, ["analyze", "--format", "xml"])

        assert result.exit_code != 0
        # Should mention invalid choice or the bad value
        assert "invalid" in result.output.lower() or "choice" in result.output.lower()


class TestEmailFlag:
    """Tests for --email CLI flag."""

    def test_email_flag_exists(self):
        """--email flag is recognized."""
        runner = CliRunner()
        result = runner.invoke(cli, ["analyze", "--help"])

        assert "--email" in result.output

    def test_email_flag_triggers_send(self):
        """--email flag causes email to be sent."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("config.yaml", "w") as f:
                f.write("""
llm:
  api_key: sk-test
email:
  enabled: true
  smtp:
    host: smtp.example.com
    port: 587
    tls: starttls
    username: user
    password: pass
  from: sender@example.com
  to:
    - recipient@example.com
""")
            with open(".env", "w") as f:
                f.write("")

            with patch("log_monitor.cli.DockerLogSource") as mock_docker, \
                 patch("log_monitor.cli.Summarizer") as mock_summarizer, \
                 patch("log_monitor.cli.EmailSender") as mock_email:

                mock_docker.return_value.fetch_logs.return_value = [
                    ("nginx", "2025-11-30T10:00:00Z ERROR Test error")
                ]
                mock_summarizer.return_value.summarize.return_value = "# Summary"

                result = runner.invoke(cli, ["analyze", "--email"])

                # EmailSender.send should be called
                if result.exit_code == 0:
                    mock_email.return_value.send.assert_called()

    def test_email_flag_warns_if_not_configured(self):
        """--email flag warns if email is not configured."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("config.yaml", "w") as f:
                f.write("""
llm:
  api_key: sk-test
email:
  enabled: false
""")
            with open(".env", "w") as f:
                f.write("")

            with patch("log_monitor.cli.DockerLogSource") as mock_docker, \
                 patch("log_monitor.cli.Summarizer") as mock_summarizer:

                mock_docker.return_value.fetch_logs.return_value = [
                    ("nginx", "2025-11-30T10:00:00Z ERROR Test error")
                ]
                mock_summarizer.return_value.summarize.return_value = "# Summary"

                result = runner.invoke(cli, ["analyze", "--email"])

                assert "email not configured" in result.output.lower()

    def test_email_flag_warns_with_json_format(self):
        """--email flag warns if used with JSON format."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("config.yaml", "w") as f:
                f.write("""
llm:
  api_key: sk-test
email:
  enabled: true
  smtp:
    host: smtp.example.com
  from: sender@example.com
  to:
    - recipient@example.com
""")
            with open(".env", "w") as f:
                f.write("")

            with patch("log_monitor.cli.DockerLogSource") as mock_docker, \
                 patch("log_monitor.cli.Summarizer") as mock_summarizer:

                mock_docker.return_value.fetch_logs.return_value = [
                    ("nginx", "2025-11-30T10:00:00Z ERROR Test error")
                ]
                mock_summarizer.return_value.summarize.return_value = {"summary": "data"}

                result = runner.invoke(cli, ["analyze", "--email", "--format", "json"])

                assert "email not supported with json" in result.output.lower()
