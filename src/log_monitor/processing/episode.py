"""Episode building - grouping related log events."""

from datetime import timedelta

from log_monitor.config import EpisodeConfig
from log_monitor.models import Episode, LogEvent


class EpisodeBuilder:
    """Groups log events into coherent episodes.

    Episode boundaries are triggered by:
    - Time gap exceeding configured threshold
    - Container change
    - Maximum events per episode reached
    """

    def __init__(self, config: EpisodeConfig) -> None:
        """Initialize episode builder.

        Args:
            config: Episode configuration.
        """
        self.config = config
        self.time_gap = timedelta(minutes=config.time_gap_minutes)

    def build(self, events: list[LogEvent]) -> list[Episode]:
        """Build episodes from list of events.

        Args:
            events: List of log events (should be sorted by timestamp).

        Returns:
            List of episodes.
        """
        if not events:
            return []

        episodes: list[Episode] = []
        current_events: list[LogEvent] = []
        current_container: str | None = None

        for event in events:
            should_split = False

            if current_events:
                last_event = current_events[-1]

                # Check time gap
                time_diff = event.timestamp - last_event.timestamp
                if time_diff > self.time_gap:
                    should_split = True

                # Check container change
                if event.container != current_container:
                    should_split = True

                # Check max events
                if len(current_events) >= self.config.max_events_per_episode:
                    should_split = True

            if should_split and current_events:
                episodes.append(self._create_episode(current_events))
                current_events = []

            current_events.append(event)
            current_container = event.container

        # Don't forget the last episode
        if current_events:
            episodes.append(self._create_episode(current_events))

        return episodes

    def _create_episode(self, events: list[LogEvent]) -> Episode:
        """Create an Episode from a list of events."""
        return Episode(
            events=events,
            start_time=events[0].timestamp,
            end_time=events[-1].timestamp,
            container=events[0].container,
        )
