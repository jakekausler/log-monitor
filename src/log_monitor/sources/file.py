"""File-based log source implementation."""

import glob
import logging
import re
from datetime import datetime, UTC
from pathlib import Path

from log_monitor.config import FilesConfig
from log_monitor.sources.base import LogSource

logger = logging.getLogger(__name__)

# Common timestamp patterns at start of log lines
TIMESTAMP_PATTERNS = [
    # ISO format: 2025-11-30T10:30:00+00:00 or 2025-11-30T10:30:00Z
    r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)',
    # Space-separated: 2025-11-30 10:30:00
    r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?)',
    # Syslog format: Nov 30 10:30:00
    r'^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})',
    # Plex format: Nov 30, 2025 09:29:22.949 (with comma and optional milliseconds)
    r'^([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)',
    # Apache CLF format: [30/Nov/2025:21:26:44 +0000] - capture content inside brackets
    r'^\[(\d{1,2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}:\d{2}\s*[+-]?\d{4}?)\]',
    # IP prefix with Apache CLF: 192.168.1.1 - - [30/Nov/2025:21:26:44 +0000]
    r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\s+-\s+-\s+\[(\d{1,2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}:\d{2}\s*[+-]?\d{4}?)\]',
]


class FileLogSource(LogSource):
    """Log source that reads from files matching glob patterns."""

    def __init__(self, config: FilesConfig) -> None:
        """Initialize file log source.

        Args:
            config: File source configuration.
        """
        self.config = config
        self._compiled_patterns = [re.compile(p) for p in TIMESTAMP_PATTERNS]

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch log lines from configured files.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (source_name, log_line) tuples.
        """
        if not self.config.enabled:
            return []

        results: list[tuple[str, str]] = []

        for source in self.config.sources:
            source_logs = self._fetch_from_source(source.name, source.path, source.exclude, start_time, end_time)
            results.extend(source_logs)

        return results

    def list_containers(self) -> list[str]:
        """List configured source names.

        Returns:
            List of source names.
        """
        return [source.name for source in self.config.sources]

    def _fetch_from_source(
        self,
        name: str,
        pattern: str,
        exclude: list[str],
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch logs from a single source pattern."""
        results: list[tuple[str, str]] = []

        # Find matching files
        files = glob.glob(pattern, recursive=True)

        for file_path in files:
            # Check exclude patterns
            if self._should_exclude(file_path, exclude):
                logger.debug("Excluding file %s", file_path)
                continue

            try:
                file_logs = self._read_file(name, file_path, start_time, end_time)
                results.extend(file_logs)
            except Exception as e:
                logger.warning("Failed to read %s: %s", file_path, e)

        return results

    def _should_exclude(self, file_path: str, exclude_patterns: list[str]) -> bool:
        """Check if file should be excluded."""
        from fnmatch import fnmatch

        file_name = Path(file_path).name
        return any(fnmatch(file_name, pattern) for pattern in exclude_patterns)

    def _read_file(
        self,
        name: str,
        file_path: str,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Read and filter logs from a single file."""
        results: list[tuple[str, str]] = []

        with open(file_path, 'r', errors='replace') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue

                timestamp = self._extract_timestamp(line)
                if timestamp is None:
                    # Skip lines without timestamps (continuation lines)
                    # This prevents massive token usage from stack traces
                    continue
                elif start_time <= timestamp <= end_time:
                    results.append((name, line))

        return results

    def _extract_timestamp(self, line: str) -> datetime | None:
        """Extract timestamp from start of log line."""
        for pattern in self._compiled_patterns:
            match = pattern.match(line)
            if match:
                ts_str = match.group(1)
                return self._parse_timestamp(ts_str)
        return None

    def _parse_timestamp(self, ts_str: str) -> datetime | None:
        """Parse timestamp string to datetime."""
        # Try ISO format
        try:
            ts_str_clean = ts_str.replace('Z', '+00:00')
            dt = datetime.fromisoformat(ts_str_clean)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt
        except ValueError:
            pass

        # Try space-separated format
        try:
            dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        # Try space-separated format with milliseconds
        try:
            dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S.%f")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        # Try syslog format (assume current year)
        try:
            current_year = datetime.now().year
            dt = datetime.strptime(f"{current_year} {ts_str}", "%Y %b %d %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        # Try Plex format: Nov 30, 2025 09:29:22 or Nov 30, 2025 09:29:22.949
        try:
            # Try with milliseconds first
            dt = datetime.strptime(ts_str, "%b %d, %Y %H:%M:%S.%f")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        try:
            # Without milliseconds
            dt = datetime.strptime(ts_str, "%b %d, %Y %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        # Try Apache CLF format: 30/Nov/2025:21:26:44 +0000 or 30/Nov/2025:21:26:44
        try:
            # With timezone
            dt = datetime.strptime(ts_str.strip(), "%d/%b/%Y:%H:%M:%S %z")
            return dt
        except ValueError:
            pass

        try:
            # Without timezone
            dt = datetime.strptime(ts_str.strip(), "%d/%b/%Y:%H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        return None
