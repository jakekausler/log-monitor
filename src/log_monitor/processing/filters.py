"""Log filtering based on level and patterns."""

import re

from log_monitor.config import FiltersConfig
from log_monitor.models import Episode, LogEvent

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
    - Keyword-based importance detection (for logs without recognized levels)
    - Episode-aware filtering (keeps context around important events)
    """

    def __init__(self, config: FiltersConfig) -> None:
        """Initialize filter with configuration.

        Args:
            config: Filter configuration.
        """
        self.config = config
        self.min_level_value = LEVEL_HIERARCHY.get(config.min_level.upper(), 1)

        # Pre-compile exclude patterns
        self.exclude_patterns = [
            re.compile(pattern, re.IGNORECASE) for pattern in config.exclude_patterns
        ]

        # Pre-compile importance keywords as word-boundary patterns
        self.importance_patterns = [
            re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE)
            for kw in config.importance_keywords
        ]

    def apply(self, events: list[LogEvent]) -> list[LogEvent]:
        """Apply filters to list of events.

        Args:
            events: List of log events.

        Returns:
            Filtered list of events.
        """
        return [e for e in events if self._should_keep(e)]

    def apply_to_episodes(self, episodes: list[Episode]) -> list[Episode]:
        """Filter episodes, keeping entire episode if any event is important.

        This provides context around warnings/errors by preserving
        surrounding log events within the same episode.

        Args:
            episodes: List of episodes to filter.

        Returns:
            Episodes containing at least one important event.
        """
        return [ep for ep in episodes if self._episode_has_important_event(ep)]

    def _episode_has_important_event(self, episode: Episode) -> bool:
        """Check if episode contains at least one event meeting filter criteria."""
        for event in episode.events:
            if self._is_important(event):
                return True
        return False

    def _is_important(self, event: LogEvent) -> bool:
        """Check if event meets the importance criteria.

        An event is important if:
        1. It has a recognized log level >= min_level, OR
        2. It has an unknown log level but contains an importance keyword

        Note: Exclude patterns still apply - we don't want noisy errors.
        """
        # Check exclude patterns first - excluded events are never important
        for pattern in self.exclude_patterns:
            if pattern.search(event.message):
                return False

        # Check if level is recognized
        level_upper = event.level.upper()
        event_level = LEVEL_HIERARCHY.get(level_upper, None)

        if event_level is not None:
            # Known level - use level hierarchy
            return event_level >= self.min_level_value
        else:
            # Unknown level - check for importance keywords
            for pattern in self.importance_patterns:
                if pattern.search(event.message):
                    return True
            return False

    def _should_keep(self, event: LogEvent) -> bool:
        """Check if event passes all filters.

        Uses same logic as _is_important for consistency.
        """
        return self._is_important(event)
