"""Journald log source implementation."""

import json
import logging
import subprocess
from datetime import datetime, UTC

from log_monitor.config import SystemLogsConfig
from log_monitor.sources.base import LogSource

logger = logging.getLogger(__name__)

# Map priority names to journald priority levels
PRIORITY_LEVELS = {
    "emerg": 0,
    "alert": 1,
    "crit": 2,
    "err": 3,
    "error": 3,
    "warning": 4,
    "warn": 4,
    "notice": 5,
    "info": 6,
    "debug": 7,
}


class JournaldLogSource(LogSource):
    """Log source that reads from systemd journal."""

    def __init__(self, config: SystemLogsConfig) -> None:
        """Initialize journald log source.

        Args:
            config: System logs configuration.
        """
        self.config = config

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch log entries from journald.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (source_name, log_line) tuples.
        """
        if not self.config.journald.enabled:
            return []

        results: list[tuple[str, str]] = []

        # Get priority level
        priority = PRIORITY_LEVELS.get(
            self.config.journald.priority.lower(), 4
        )

        # Build journalctl command
        cmd = [
            "journalctl",
            "--output=json",
            f"--since={start_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"--until={end_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"--priority={priority}",
        ]

        # Add unit filters
        for unit in self.config.journald.units:
            cmd.extend(["--unit", unit])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode != 0:
                logger.warning("journalctl failed: %s", result.stderr)
                return []

            # Parse JSON output
            for line in result.stdout.strip().split('\n'):
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    parsed = self._parse_entry(entry)
                    if parsed:
                        results.append(parsed)
                except json.JSONDecodeError:
                    logger.debug("Failed to parse journald entry: %s", line)

        except subprocess.TimeoutExpired:
            logger.warning("journalctl timed out")
        except FileNotFoundError:
            logger.warning("journalctl not found - is systemd installed?")
        except Exception as e:
            logger.warning("Failed to fetch journald logs: %s", e)

        return results

    def list_containers(self) -> list[str]:
        """List source names for configured units.

        Returns:
            List of source names in format 'journald:unit'.
        """
        names = []
        if self.config.journald.enabled:
            for unit in self.config.journald.units:
                names.append(f"journald:{unit}")
        return names

    def _parse_entry(self, entry: dict) -> tuple[str, str] | None:
        """Parse a journald JSON entry into (source, line) tuple."""
        message = entry.get("MESSAGE", "")
        if not message:
            return None

        # Get unit name
        unit = entry.get("_SYSTEMD_UNIT", "")
        if unit.endswith(".service"):
            unit = unit[:-8]
        source_name = f"journald:{unit}" if unit else "journald:system"

        # Get timestamp
        timestamp_us = entry.get("__REALTIME_TIMESTAMP")
        if timestamp_us:
            try:
                timestamp = datetime.fromtimestamp(int(timestamp_us) / 1_000_000, tz=UTC)
                ts_str = timestamp.isoformat()
            except (ValueError, OSError):
                ts_str = ""
        else:
            ts_str = ""

        # Get priority and convert to level
        priority = entry.get("PRIORITY", 6)
        level = self._priority_to_level(int(priority))

        # Format log line
        log_line = f"{ts_str} {level} {message}" if ts_str else f"{level} {message}"

        return (source_name, log_line)

    def _priority_to_level(self, priority: int) -> str:
        """Convert journald priority to log level."""
        if priority <= 3:
            return "ERROR"
        elif priority == 4:
            return "WARN"
        elif priority <= 6:
            return "INFO"
        else:
            return "DEBUG"
