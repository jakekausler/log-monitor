"""Tests for episode building."""

from datetime import datetime, timezone, timedelta

import pytest

from log_monitor.config import EpisodeConfig
from log_monitor.models import LogEvent, Episode
from log_monitor.processing.episode import EpisodeBuilder


class TestEpisodeBuilder:
    """Test episode grouping functionality."""

    @pytest.fixture
    def config(self) -> EpisodeConfig:
        """Create episode config for testing."""
        return EpisodeConfig(time_gap_minutes=5, max_events_per_episode=100)

    @pytest.fixture
    def make_event(self):
        """Factory for creating test events with specific timestamps."""
        def _make(
            minutes_offset: int,
            container: str = "app",
            level: str = "INFO",
            message: str = "test message",
        ) -> LogEvent:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            ts = base + timedelta(minutes=minutes_offset)
            return LogEvent(
                timestamp=ts,
                container=container,
                level=level,
                message=message,
                raw_lines=[f"{ts.isoformat()} {level} {message}"],
            )
        return _make

    def test_groups_events_within_time_window(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """Events within time gap are grouped together."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0),  # 10:00
            make_event(1),  # 10:01
            make_event(2),  # 10:02
        ]

        episodes = builder.build(events)

        assert len(episodes) == 1
        assert episodes[0].event_count == 3

    def test_splits_on_time_gap(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """New episode starts after time gap exceeded."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0),   # 10:00 - episode 1
            make_event(1),   # 10:01 - episode 1
            make_event(10),  # 10:10 - episode 2 (5+ min gap)
            make_event(11),  # 10:11 - episode 2
        ]

        episodes = builder.build(events)

        assert len(episodes) == 2
        assert episodes[0].event_count == 2
        assert episodes[1].event_count == 2

    def test_splits_on_container_change(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """New episode starts when container changes."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0, container="nginx"),
            make_event(1, container="nginx"),
            make_event(2, container="postgres"),  # different container
            make_event(3, container="postgres"),
        ]

        episodes = builder.build(events)

        assert len(episodes) == 2
        assert episodes[0].container == "nginx"
        assert episodes[1].container == "postgres"

    def test_splits_on_max_events(self, make_event) -> None:
        """New episode starts when max events reached."""
        config = EpisodeConfig(time_gap_minutes=5, max_events_per_episode=3)
        builder = EpisodeBuilder(config)

        events = [make_event(i) for i in range(7)]  # 7 events

        episodes = builder.build(events)

        assert len(episodes) == 3
        assert episodes[0].event_count == 3
        assert episodes[1].event_count == 3
        assert episodes[2].event_count == 1

    def test_episode_timestamps(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """Episode has correct start and end times."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0),
            make_event(2),
            make_event(4),
        ]

        episodes = builder.build(events)

        assert episodes[0].start_time == events[0].timestamp
        assert episodes[0].end_time == events[-1].timestamp

    def test_empty_input(self, config: EpisodeConfig) -> None:
        """Empty input returns empty list."""
        builder = EpisodeBuilder(config)

        episodes = builder.build([])

        assert episodes == []

    def test_single_event(self, config: EpisodeConfig, make_event) -> None:
        """Single event creates single episode."""
        builder = EpisodeBuilder(config)

        events = [make_event(0)]

        episodes = builder.build(events)

        assert len(episodes) == 1
        assert episodes[0].event_count == 1
