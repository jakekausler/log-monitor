"""Log parsing and multi-line event reconstruction."""

import re
from datetime import UTC, datetime
from typing import Any

from log_monitor.models import LogEvent

# Docker timestamp format: 2025-11-29T10:00:00.000000000Z
DOCKER_TIMESTAMP_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.?\d*Z?)\s*(.*)")

# Log level patterns
LOG_LEVEL_PATTERN = re.compile(
    r"^(DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\b\s*(.*)",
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
            # Try to match timestamp (indicates new log entry)
            ts_match = DOCKER_TIMESTAMP_PATTERN.match(line)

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
        """Parse Docker timestamp string to datetime."""
        # Handle nanosecond precision by truncating
        # Docker: 2025-11-29T10:00:00.000000000Z
        if "." in ts_str:
            base, frac = ts_str.split(".")
            # Keep only 6 digits for microseconds
            frac = frac.rstrip("Z")[:6].ljust(6, "0")
            ts_str = f"{base}.{frac}Z"

        try:
            return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(UTC)

    def _finalize_event(self, event_data: dict[str, Any]) -> LogEvent:
        """Convert accumulated event data into LogEvent."""
        remainder = event_data["remainder"]

        # Try to extract log level
        level_match = LOG_LEVEL_PATTERN.match(remainder)
        if level_match:
            level = level_match.group(1).upper()
            message = level_match.group(2)
        else:
            level = "INFO"
            message = remainder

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
