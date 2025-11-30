"""Tests for syslog file source."""

from datetime import datetime, UTC, timedelta
from pathlib import Path

import pytest

from log_monitor.sources.syslog import SyslogFileSource
from log_monitor.config import SystemLogsConfig, JournaldConfig, SyslogSourceConfig


class TestSyslogFileSource:
    """Tests for SyslogFileSource class."""

    @pytest.fixture
    def log_dir(self, tmp_path):
        """Create temp log directory."""
        return tmp_path

    @pytest.fixture
    def auth_log(self, log_dir):
        """Create sample auth.log."""
        now = datetime.now(UTC)
        log_file = log_dir / "auth.log"
        # Syslog format: Mon DD HH:MM:SS hostname service[pid]: message
        lines = [
            f"Nov 30 10:00:00 server sshd[1234]: Accepted publickey for user\n",
            f"Nov 30 10:05:00 server sudo[1235]: user : TTY=pts/0 ; PWD=/home/user ; COMMAND=/bin/ls\n",
        ]
        log_file.write_text("".join(lines))
        return log_file

    def test_fetch_logs_returns_empty_when_disabled(self, log_dir):
        """fetch_logs returns empty when all sources disabled."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=False),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = SyslogFileSource(config, log_base_path=log_dir)

        logs = source.fetch_logs(
            datetime.now(UTC) - timedelta(hours=1),
            datetime.now(UTC),
        )

        assert logs == []

    def test_fetch_logs_reads_auth_log(self, log_dir, auth_log):
        """fetch_logs reads auth.log when enabled."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=True),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = SyslogFileSource(config, log_base_path=log_dir)

        # Use time window that includes our test logs
        start = datetime(2025, 11, 30, 9, 0, 0, tzinfo=UTC)
        end = datetime(2025, 11, 30, 11, 0, 0, tzinfo=UTC)

        logs = source.fetch_logs(start, end)

        assert len(logs) == 2
        assert all(log[0] == "auth" for log in logs)
        assert any("sshd" in log[1] for log in logs)
        assert any("sudo" in log[1] for log in logs)

    def test_list_containers_returns_enabled_sources(self, log_dir):
        """list_containers returns names of enabled sources."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=True),
            cron=SyslogSourceConfig(enabled=True),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = SyslogFileSource(config, log_base_path=log_dir)

        containers = source.list_containers()

        assert "auth" in containers
        assert "cron" in containers
        assert "kernel" not in containers
