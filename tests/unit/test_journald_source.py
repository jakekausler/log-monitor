"""Tests for journald log source."""

from datetime import datetime, UTC, timedelta
from unittest.mock import patch, MagicMock

import pytest

from log_monitor.sources.journald import JournaldLogSource
from log_monitor.config import SystemLogsConfig, JournaldConfig, SyslogSourceConfig


class TestJournaldLogSource:
    """Tests for JournaldLogSource class."""

    @pytest.fixture
    def config(self):
        """Create system logs config with journald enabled."""
        return SystemLogsConfig(
            journald=JournaldConfig(
                enabled=True,
                units=["nginx", "docker"],
                priority="warning",
            ),
            auth=SyslogSourceConfig(enabled=False),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )

    def test_fetch_logs_returns_empty_when_disabled(self):
        """fetch_logs returns empty list when journald disabled."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=False),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = JournaldLogSource(config)

        logs = source.fetch_logs(
            datetime.now(UTC) - timedelta(hours=1),
            datetime.now(UTC),
        )

        assert logs == []

    def test_list_containers_returns_unit_names(self, config):
        """list_containers returns configured unit names."""
        source = JournaldLogSource(config)

        containers = source.list_containers()

        assert "journald:nginx" in containers
        assert "journald:docker" in containers

    @patch("log_monitor.sources.journald.subprocess")
    def test_fetch_logs_calls_journalctl(self, mock_subprocess, config):
        """fetch_logs uses journalctl command."""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = '{"__REALTIME_TIMESTAMP": "1732968000000000", "_SYSTEMD_UNIT": "nginx.service", "MESSAGE": "Test log"}\n'
        mock_subprocess.run.return_value = mock_result

        source = JournaldLogSource(config)
        start = datetime(2025, 11, 30, 10, 0, 0, tzinfo=UTC)
        end = datetime(2025, 11, 30, 11, 0, 0, tzinfo=UTC)

        logs = source.fetch_logs(start, end)

        # Verify journalctl was called
        mock_subprocess.run.assert_called()
        call_args = mock_subprocess.run.call_args
        assert "journalctl" in call_args[0][0]
