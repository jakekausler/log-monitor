"""Tests for file log source."""

from datetime import datetime, UTC, timedelta
from pathlib import Path

import pytest

from log_monitor.sources.file import FileLogSource
from log_monitor.config import FilesConfig, FileSourceEntry


class TestFileLogSource:
    """Tests for FileLogSource class."""

    @pytest.fixture
    def log_dir(self, tmp_path):
        """Create temp directory with log files."""
        logs = tmp_path / "logs"
        logs.mkdir()
        return logs

    @pytest.fixture
    def sample_log_file(self, log_dir):
        """Create a sample log file with timestamps."""
        log_file = log_dir / "app.log"
        now = datetime.now(UTC)
        lines = [
            f"{(now - timedelta(hours=2)).isoformat()} INFO Starting application\n",
            f"{(now - timedelta(hours=1)).isoformat()} ERROR Database connection failed\n",
            f"{now.isoformat()} WARN Retry attempt 3\n",
        ]
        log_file.write_text("".join(lines))
        return log_file

    def test_fetch_logs_returns_tuples(self, log_dir, sample_log_file):
        """fetch_logs returns list of (source_name, line) tuples."""
        config = FilesConfig(
            enabled=True,
            sources=[FileSourceEntry(name="app", path=str(log_dir / "*.log"))],
        )
        source = FileLogSource(config)

        start = datetime.now(UTC) - timedelta(hours=3)
        end = datetime.now(UTC)

        logs = source.fetch_logs(start, end)

        assert len(logs) == 3
        assert all(isinstance(log, tuple) and len(log) == 2 for log in logs)
        assert all(log[0] == "app" for log in logs)

    def test_fetch_logs_filters_by_time(self, log_dir, sample_log_file):
        """fetch_logs only returns logs within time window."""
        config = FilesConfig(
            enabled=True,
            sources=[FileSourceEntry(name="app", path=str(log_dir / "*.log"))],
        )
        source = FileLogSource(config)

        # Only last 30 minutes
        start = datetime.now(UTC) - timedelta(minutes=30)
        end = datetime.now(UTC)

        logs = source.fetch_logs(start, end)

        # Should only get the most recent log entry
        assert len(logs) == 1
        assert "WARN" in logs[0][1]

    def test_list_containers_returns_source_names(self, log_dir, sample_log_file):
        """list_containers returns configured source names."""
        config = FilesConfig(
            enabled=True,
            sources=[
                FileSourceEntry(name="app", path=str(log_dir / "*.log")),
                FileSourceEntry(name="nginx", path="/var/log/nginx/*.log"),
            ],
        )
        source = FileLogSource(config)

        containers = source.list_containers()

        assert containers == ["app", "nginx"]
