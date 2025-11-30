"""Syslog file source implementation."""

import logging
import re
from datetime import datetime, UTC
from pathlib import Path

from log_monitor.config import SystemLogsConfig
from log_monitor.sources.base import LogSource

logger = logging.getLogger(__name__)

# Syslog timestamp pattern: Mon DD HH:MM:SS
SYSLOG_TS_PATTERN = re.compile(r'^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})')

# Default log file paths by distro
LOG_PATHS = {
    "auth": ["/var/log/auth.log", "/var/log/secure"],
    "cron": ["/var/log/cron", "/var/log/cron.log"],
    "kernel": ["/var/log/kern.log", "/var/log/dmesg"],
}


class SyslogFileSource(LogSource):
    """Log source that reads from syslog files."""

    def __init__(
        self,
        config: SystemLogsConfig,
        log_base_path: Path | None = None,
    ) -> None:
        """Initialize syslog file source.

        Args:
            config: System logs configuration.
            log_base_path: Base path for log files (for testing).
        """
        self.config = config
        self.log_base_path = log_base_path

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch log entries from syslog files.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (source_name, log_line) tuples.
        """
        results: list[tuple[str, str]] = []

        sources_to_check = []
        if self.config.auth.enabled:
            sources_to_check.append(("auth", LOG_PATHS["auth"]))
        if self.config.cron.enabled:
            sources_to_check.append(("cron", LOG_PATHS["cron"]))
        if self.config.kernel.enabled:
            sources_to_check.append(("kernel", LOG_PATHS["kernel"]))

        for source_name, paths in sources_to_check:
            source_logs = self._fetch_from_paths(
                source_name, paths, start_time, end_time
            )
            results.extend(source_logs)

        return results

    def list_containers(self) -> list[str]:
        """List enabled syslog source names.

        Returns:
            List of enabled source names.
        """
        names = []
        if self.config.auth.enabled:
            names.append("auth")
        if self.config.cron.enabled:
            names.append("cron")
        if self.config.kernel.enabled:
            names.append("kernel")
        return names

    def _fetch_from_paths(
        self,
        source_name: str,
        paths: list[str],
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Try to fetch logs from a list of possible paths."""
        for path_str in paths:
            # Use test base path if provided
            if self.log_base_path:
                path = self.log_base_path / Path(path_str).name
            else:
                path = Path(path_str)

            if path.exists():
                try:
                    return self._read_log_file(source_name, path, start_time, end_time)
                except Exception as e:
                    logger.warning("Failed to read %s: %s", path, e)

        logger.debug("No log file found for %s", source_name)
        return []

    def _read_log_file(
        self,
        source_name: str,
        path: Path,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Read and filter logs from a syslog file."""
        results: list[tuple[str, str]] = []
        current_year = datetime.now().year

        with open(path, 'r', errors='replace') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue

                timestamp = self._parse_syslog_timestamp(line, current_year)
                if timestamp is None:
                    # Include lines we can't parse
                    results.append((source_name, line))
                elif start_time <= timestamp <= end_time:
                    results.append((source_name, line))

        return results

    def _parse_syslog_timestamp(self, line: str, year: int) -> datetime | None:
        """Parse syslog timestamp from line."""
        match = SYSLOG_TS_PATTERN.match(line)
        if not match:
            return None

        ts_str = match.group(1)
        try:
            dt = datetime.strptime(f"{year} {ts_str}", "%Y %b %d %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            return None
