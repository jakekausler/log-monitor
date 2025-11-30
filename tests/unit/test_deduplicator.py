"""Tests for episode deduplication."""

from datetime import UTC, datetime, timedelta

import pytest

from log_monitor.config import DeduplicationConfig
from log_monitor.models import DeduplicatedEpisode, Episode, LogEvent
from log_monitor.processing.deduplicator import EpisodeDeduplicator


class TestEpisodeDeduplicator:
    """Test episode deduplication functionality."""

    @pytest.fixture
    def config(self) -> DeduplicationConfig:
        """Create deduplication config for testing."""
        return DeduplicationConfig(enabled=True, min_occurrences=2)

    @pytest.fixture
    def make_episode(self):
        """Factory for creating test episodes."""

        def _make(
            minutes_offset: int = 0,
            container: str = "app",
            message: str = "test error",
            level: str = "ERROR",
        ) -> Episode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            start = base + timedelta(minutes=minutes_offset)
            end = start + timedelta(seconds=30)
            event = LogEvent(
                timestamp=start,
                container=container,
                level=level,
                message=message,
                raw_lines=["test"],
            )
            return Episode(
                events=[event],
                start_time=start,
                end_time=end,
                container=container,
            )

        return _make

    def test_groups_identical_episodes(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Episodes with same container and message are grouped."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Connection failed"),
            make_episode(5, message="Connection failed"),
            make_episode(10, message="Connection failed"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 1
        assert result[0].occurrence_count == 3
        assert result[0].representative.events[0].message == "Connection failed"

    def test_keeps_different_episodes_separate(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Episodes with different messages stay separate."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Error A"),
            make_episode(5, message="Error B"),
            make_episode(10, message="Error C"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 3
        assert all(d.occurrence_count == 1 for d in result)

    def test_groups_by_container(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Same message in different containers stays separate."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, container="nginx", message="Error"),
            make_episode(5, container="postgres", message="Error"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 2

    def test_tracks_time_range(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Grouped episodes track first and last occurrence."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Error"),
            make_episode(30, message="Error"),
            make_episode(60, message="Error"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert result[0].first_occurrence == episodes[0].start_time
        assert result[0].last_occurrence == episodes[2].end_time

    def test_disabled_returns_wrapped_episodes(self, make_episode) -> None:
        """When disabled, returns episodes wrapped as DeduplicatedEpisode."""
        config = DeduplicationConfig(enabled=False)
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Error"),
            make_episode(5, message="Error"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 2
        assert all(d.occurrence_count == 1 for d in result)

    def test_respects_min_occurrences(self, make_episode) -> None:
        """Only groups episodes meeting min_occurrences threshold."""
        config = DeduplicationConfig(enabled=True, min_occurrences=3)
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Rare error"),
            make_episode(5, message="Rare error"),  # Only 2 occurrences
            make_episode(10, message="Common error"),
            make_episode(15, message="Common error"),
            make_episode(20, message="Common error"),  # 3 occurrences
        ]

        result = deduplicator.deduplicate(episodes)

        # "Rare error" appears twice but min is 3, so stays separate
        # "Common error" appears 3 times, gets grouped
        assert len(result) == 3  # 2 rare + 1 grouped common
        rare = [d for d in result if d.representative.events[0].message == "Rare error"]
        common = [d for d in result if d.representative.events[0].message == "Common error"]
        assert len(rare) == 2
        assert all(d.occurrence_count == 1 for d in rare)
        assert len(common) == 1
        assert common[0].occurrence_count == 3

    def test_empty_input(self, config: DeduplicationConfig) -> None:
        """Empty input returns empty list."""
        deduplicator = EpisodeDeduplicator(config)

        result = deduplicator.deduplicate([])

        assert result == []

    def test_signature_uses_first_event_message(
        self, config: DeduplicationConfig
    ) -> None:
        """Signature is based on first event message only."""
        base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)

        # Episode with multiple events - signature uses first event
        events1 = [
            LogEvent(
                timestamp=base,
                container="app",
                level="ERROR",
                message="Primary error",
                raw_lines=["test"],
            ),
            LogEvent(
                timestamp=base + timedelta(seconds=1),
                container="app",
                level="INFO",
                message="Context info",
                raw_lines=["test"],
            ),
        ]
        ep1 = Episode(
            events=events1,
            start_time=base,
            end_time=base + timedelta(seconds=1),
            container="app",
        )

        events2 = [
            LogEvent(
                timestamp=base + timedelta(minutes=5),
                container="app",
                level="ERROR",
                message="Primary error",
                raw_lines=["test"],
            ),
            LogEvent(
                timestamp=base + timedelta(minutes=5, seconds=1),
                container="app",
                level="INFO",
                message="Different context",
                raw_lines=["test"],
            ),
        ]
        ep2 = Episode(
            events=events2,
            start_time=base + timedelta(minutes=5),
            end_time=base + timedelta(minutes=5, seconds=1),
            container="app",
        )

        deduplicator = EpisodeDeduplicator(config)
        result = deduplicator.deduplicate([ep1, ep2])

        # Should be grouped because first event message matches
        assert len(result) == 1
        assert result[0].occurrence_count == 2
