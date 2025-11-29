"""Log filtering based on level and patterns."""

import re

from log_monitor.config import FiltersConfig
from log_monitor.models import LogEvent


# Log level hierarchy (higher number = more severe)
LEVEL_HIERARCHY = {
    "DEBUG": 0,
    "INFO": 1,
    "WARN": 2,
    "WARNING": 2,
    "ERROR": 3,
    "FATAL": 4,
    "CRITICAL": 4,
}


class LogFilter:
    """Filters log events based on configuration.

    Supports:
    - Minimum log level filtering
    - Regex pattern exclusion
    """

    def __init__(self, config: FiltersConfig) -> None:
        """Initialize filter with configuration.

        Args:
            config: Filter configuration.
        """
        self.config = config
        self.min_level_value = LEVEL_HIERARCHY.get(
            config.min_level.upper(), 1
        )

        # Pre-compile exclude patterns
        self.exclude_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in config.exclude_patterns
        ]

    def apply(self, events: list[LogEvent]) -> list[LogEvent]:
        """Apply filters to list of events.

        Args:
            events: List of log events.

        Returns:
            Filtered list of events.
        """
        return [e for e in events if self._should_keep(e)]

    def _should_keep(self, event: LogEvent) -> bool:
        """Check if event passes all filters."""
        # Check log level
        event_level = LEVEL_HIERARCHY.get(event.level.upper(), 1)
        if event_level < self.min_level_value:
            return False

        # Check exclude patterns
        for pattern in self.exclude_patterns:
            if pattern.search(event.message):
                return False

        return True
