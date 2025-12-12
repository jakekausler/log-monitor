"""Log filtering based on level and patterns."""

import re

from log_monitor.config import FiltersConfig
from log_monitor.models import Episode, LogEvent

# Log level hierarchy (higher number = more severe)
# UNKNOWN is not in hierarchy - will trigger keyword-based filtering
LEVEL_HIERARCHY = {
    "DEBUG": 0,
    "INFO": 1,
    "WARN": 2,
    "WARNING": 2,
    "ERROR": 3,
    "FATAL": 4,
    "CRITICAL": 4,
    # Note: "UNKNOWN" intentionally NOT included - triggers keyword matching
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

    def apply_to_episodes(
        self, episodes: list[Episode], strip_excluded: bool = True
    ) -> list[Episode]:
        """Filter episodes, keeping entire episode if any event is important.

        This provides context around warnings/errors by preserving
        surrounding log events within the same episode.

        Args:
            episodes: List of episodes to filter.
            strip_excluded: If True, remove events matching exclude patterns
                from kept episodes (reduces noise in context).

        Returns:
            Episodes containing at least one important event.
        """
        kept = [ep for ep in episodes if self._episode_has_important_event(ep)]

        if strip_excluded:
            kept = self._strip_excluded_events(kept)

        return kept

    def _strip_excluded_events(self, episodes: list[Episode]) -> list[Episode]:
        """Remove events matching exclude patterns from episodes.

        This filters out noisy context (like MQTT publish messages) while
        keeping the important events that caused the episode to be retained.

        Args:
            episodes: Episodes to filter.

        Returns:
            Episodes with excluded events removed.
        """
        result = []
        for ep in episodes:
            filtered_events = [
                e for e in ep.events if not self._matches_exclude_pattern(e)
            ]
            # Only keep episode if it still has events
            if filtered_events:
                result.append(
                    Episode(
                        container=ep.container,
                        events=filtered_events,
                        start_time=ep.start_time,
                        end_time=ep.end_time,
                    )
                )
        return result

    def _matches_exclude_pattern(self, event: LogEvent) -> bool:
        """Check if event matches any exclude pattern."""
        for pattern in self.exclude_patterns:
            if pattern.search(event.message):
                return True
        return False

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
        2. It contains an importance keyword in the message (regardless of level)

        This ensures logs like zigbee2mqtt's "[timestamp] warning: message" are
        caught even if parsed as INFO, because "warning" appears in the message.

        Note: Exclude patterns still apply - we don't want noisy errors.
        """
        # Check exclude patterns first - excluded events are never important
        for pattern in self.exclude_patterns:
            if pattern.search(event.message):
                return False

        # Check if level is recognized and meets threshold
        level_upper = event.level.upper()
        event_level = LEVEL_HIERARCHY.get(level_upper, None)

        if event_level is not None and event_level >= self.min_level_value:
            # Known level meets threshold - definitely important
            return True

        # Check for importance keywords in message
        # This catches cases where:
        # - Level is below threshold but message contains "error", "warning", etc.
        # - Level is UNKNOWN and message contains important keywords
        for pattern in self.importance_patterns:
            if pattern.search(event.message):
                return True

        return False

    def _should_keep(self, event: LogEvent) -> bool:
        """Check if event passes all filters.

        Uses same logic as _is_important for consistency.
        """
        return self._is_important(event)
