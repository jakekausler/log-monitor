"""Log parsing and multi-line event reconstruction."""

import re
from datetime import UTC, datetime
from typing import Any

from log_monitor.models import LogEvent

# ANSI escape code pattern for stripping color codes
ANSI_ESCAPE_PATTERN = re.compile(r"\x1b\[[0-9;]*m")

# Docker timestamp format: 2025-11-29T10:00:00.000000000Z
DOCKER_TIMESTAMP_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.?\d*Z?)\s*(.*)")

# Alternative timestamp format: 2025-11-29 10:00:00.000 (space-separated, used by some apps)
ALT_TIMESTAMP_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.?\d*)\s*(.*)")

# Plex format: Nov 30, 2025 09:29:22.949 (with comma and optional milliseconds)
PLEX_TIMESTAMP_PATTERN = re.compile(r"^([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s*(.*)")

# Apache CLF format: [30/Nov/2025:21:26:44 +0000] or with IP prefix
# Matches: "[timestamp]" or "IP - - [timestamp]"
APACHE_CLF_PATTERN = re.compile(
    r"^(?:\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\s+-\s+-\s+)?"
    r"\[(\d{1,2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}:\d{2}\s*[+-]?\d{4}?)\]\s*(.*)"
)

# Standard log levels to detect
LOG_LEVELS = r"DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL|WRN|ERR|LOG"

# Log level patterns - multiple formats supported
# Each pattern returns (level, message) groups

# Pattern 1: Level at start of line (e.g., "ERROR some message")
LOG_LEVEL_START_PATTERN = re.compile(
    rf"^({LOG_LEVELS})\b[:\s]*\s*(.*)",
    re.IGNORECASE,
)

# Pattern 2: Level after timestamp (e.g., "2025-11-29 18:57:13.734 ERROR (MainThread)")
LOG_LEVEL_AFTER_TS_PATTERN = re.compile(
    rf"^\d{{4}}-\d{{2}}-\d{{2}}\s+\d{{2}}:\d{{2}}:\d{{2}}\.?\d*\s+"
    rf"({LOG_LEVELS})\b\s*(.*)",
    re.IGNORECASE,
)

# Pattern 3: [timestamp] level: format (e.g., "[2025-11-29 00:01:53] warning: z2m:")
# Used by zigbee2mqtt, frigate, and others
LOG_LEVEL_BRACKET_TS_PATTERN = re.compile(
    rf"^\[\d{{4}}-\d{{2}}-\d{{2}}\s+\d{{2}}:\d{{2}}:\d{{2}}\]\s*({LOG_LEVELS})\b[:\s]*\s*(.*)",
    re.IGNORECASE,
)

# Pattern 4: Level anywhere in line with word boundary (fallback)
# Captures level and everything after it
LOG_LEVEL_ANYWHERE_PATTERN = re.compile(
    rf"\b({LOG_LEVELS})\b[:\s]+\s*(.*)",
    re.IGNORECASE,
)

# Pattern 5: PostgreSQL format "timestamp UTC [pid] LEVEL:"
LOG_LEVEL_POSTGRES_PATTERN = re.compile(
    rf"^\d{{4}}-\d{{2}}-\d{{2}}\s+\d{{2}}:\d{{2}}:\d{{2}}\.\d+\s+UTC\s+\[\d+\]\s+({LOG_LEVELS})\b[:\s]*\s*(.*)",
    re.IGNORECASE,
)

# Pattern 6: RFC3339 timestamp then level (e.g., "2025-11-29T21:28:46Z WARN [openvpn]")
LOG_LEVEL_RFC3339_PATTERN = re.compile(
    rf"^\d{{4}}-\d{{2}}-\d{{2}}T\d{{2}}:\d{{2}}:\d{{2}}Z?\s+({LOG_LEVELS})\b\s*(.*)",
    re.IGNORECASE,
)

# Pattern 7: Node-RED/Frigate style - "DD Mon HH:MM:SS - [level]"
LOG_LEVEL_NODE_PATTERN = re.compile(
    rf"^\d{{1,2}}\s+\w{{3}}\s+\d{{2}}:\d{{2}}:\d{{2}}\s+-\s+\[({LOG_LEVELS})\]\s*(.*)",
    re.IGNORECASE,
)

# Pattern 8: Frigate module format - "module.name      LEVEL   : message"
LOG_LEVEL_MODULE_PATTERN = re.compile(
    rf"^[\w.]+\s+({LOG_LEVELS})\s*:\s*(.*)",
    re.IGNORECASE,
)


class LogParser:
    """Parses raw log lines into structured LogEvent objects.

    Handles:
    - Docker timestamp format
    - Multi-line log reconstruction (stack traces, JSON)
    - Log level extraction
    """

    def parse(self, lines: list[tuple[str, str]]) -> list[LogEvent]:
        """Parse raw log lines into LogEvent objects.

        Args:
            lines: List of (container_name, log_line) tuples.

        Returns:
            List of reconstructed LogEvent objects.
        """
        if not lines:
            return []

        events: list[LogEvent] = []
        current_event: dict[str, Any] | None = None

        for container, line in lines:
            # Strip ANSI color codes
            clean_line = ANSI_ESCAPE_PATTERN.sub("", line)

            # Try to match timestamp (indicates new log entry)
            # Try patterns in order of specificity
            ts_match = DOCKER_TIMESTAMP_PATTERN.match(clean_line)
            if not ts_match:
                ts_match = ALT_TIMESTAMP_PATTERN.match(clean_line)
            if not ts_match:
                ts_match = PLEX_TIMESTAMP_PATTERN.match(clean_line)
            if not ts_match:
                ts_match = APACHE_CLF_PATTERN.match(clean_line)

            if ts_match:
                # Save previous event if exists
                if current_event is not None:
                    events.append(self._finalize_event(current_event))

                # Start new event
                timestamp_str = ts_match.group(1)
                remainder = ts_match.group(2).strip()

                current_event = {
                    "timestamp": self._parse_timestamp(timestamp_str),
                    "container": container,
                    "remainder": remainder,
                    "raw_lines": [line],
                }
            elif current_event is not None:
                # Continuation line - append to current event
                if current_event["container"] == container:
                    current_event["raw_lines"].append(line)
                else:
                    # Different container, treat as new event
                    events.append(self._finalize_event(current_event))
                    current_event = {
                        "timestamp": datetime.now(UTC),
                        "container": container,
                        "remainder": line,
                        "raw_lines": [line],
                    }

        # Don't forget the last event
        if current_event is not None:
            events.append(self._finalize_event(current_event))

        return events

    def _parse_timestamp(self, ts_str: str) -> datetime:
        """Parse timestamp string to datetime.

        Supports multiple formats:
        - Docker: 2025-11-29T10:00:00.000000000Z
        - Space-separated: 2025-11-29 10:00:00.000
        - Plex: Nov 30, 2025 09:29:22.949
        - Apache CLF: 30/Nov/2025:21:26:44 +0000
        """
        ts_str = ts_str.strip()

        # Try Plex format first: Nov 30, 2025 09:29:22.949
        if "," in ts_str and "/" not in ts_str:
            try:
                dt = datetime.strptime(ts_str, "%b %d, %Y %H:%M:%S.%f")
                return dt.replace(tzinfo=UTC)
            except ValueError:
                pass
            try:
                dt = datetime.strptime(ts_str, "%b %d, %Y %H:%M:%S")
                return dt.replace(tzinfo=UTC)
            except ValueError:
                pass

        # Try Apache CLF format: 30/Nov/2025:21:26:44 +0000
        if "/" in ts_str and ":" in ts_str:
            try:
                dt = datetime.strptime(ts_str, "%d/%b/%Y:%H:%M:%S %z")
                return dt
            except ValueError:
                pass
            try:
                dt = datetime.strptime(ts_str, "%d/%b/%Y:%H:%M:%S")
                return dt.replace(tzinfo=UTC)
            except ValueError:
                pass

        # Handle Docker/ISO nanosecond precision by truncating
        # Docker: 2025-11-29T10:00:00.000000000Z
        # Alt:    2025-11-29 10:00:00.000

        # Convert space-separated to ISO format
        if " " in ts_str and "T" not in ts_str:
            ts_str = ts_str.replace(" ", "T")

        if "." in ts_str:
            base, frac = ts_str.split(".")
            # Keep only 6 digits for microseconds
            frac = frac.rstrip("Z")[:6].ljust(6, "0")
            ts_str = f"{base}.{frac}"
            if not ts_str.endswith("Z") and "+" not in ts_str:
                ts_str += "+00:00"
            else:
                ts_str = ts_str.replace("Z", "+00:00")
        elif not ts_str.endswith("Z") and "+" not in ts_str:
            ts_str += "+00:00"

        try:
            return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(UTC)

    def _finalize_event(self, event_data: dict[str, Any]) -> LogEvent:
        """Convert accumulated event data into LogEvent."""
        remainder = event_data["remainder"]

        # Try multiple patterns to extract log level
        # Order matters: more specific patterns first, then fallbacks
        level, message = self._extract_level(remainder)

        # Include continuation lines in message
        if len(event_data["raw_lines"]) > 1:
            continuation_lines = event_data["raw_lines"][1:]
            message = message + "\n" + "\n".join(continuation_lines)

        return LogEvent(
            timestamp=event_data["timestamp"],
            container=event_data["container"],
            level=level,
            message=message,
            raw_lines=event_data["raw_lines"],
        )

    def _extract_level(self, text: str) -> tuple[str, str]:
        """Extract log level from text using multiple pattern strategies.

        Args:
            text: The log line remainder (after Docker timestamp stripped).

        Returns:
            Tuple of (level, message). Level defaults to "UNKNOWN" if not found.
        """
        # Try patterns in order of specificity
        patterns = [
            # Most specific formats first
            LOG_LEVEL_BRACKET_TS_PATTERN,  # [timestamp] level:
            LOG_LEVEL_POSTGRES_PATTERN,     # PostgreSQL format
            LOG_LEVEL_RFC3339_PATTERN,      # RFC3339 timestamp + level
            LOG_LEVEL_NODE_PATTERN,         # Node-RED style
            LOG_LEVEL_AFTER_TS_PATTERN,     # timestamp level
            LOG_LEVEL_MODULE_PATTERN,       # module.name LEVEL:
            LOG_LEVEL_START_PATTERN,        # Level at start
            LOG_LEVEL_ANYWHERE_PATTERN,     # Level anywhere (fallback)
        ]

        for pattern in patterns:
            match = pattern.search(text) if pattern == LOG_LEVEL_ANYWHERE_PATTERN else pattern.match(text)
            if match:
                level = self._normalize_level(match.group(1))
                message = match.group(2) if match.lastindex >= 2 else text
                return level, message

        # No level found - return UNKNOWN so filter can use keyword matching
        return "UNKNOWN", text

    def _normalize_level(self, level: str) -> str:
        """Normalize log level to standard form."""
        level = level.upper()
        # Map abbreviations and variants to standard levels
        level_map = {
            "WRN": "WARNING",
            "WARN": "WARNING",
            "ERR": "ERROR",
            "LOG": "INFO",  # PostgreSQL LOG is informational
        }
        return level_map.get(level, level)
