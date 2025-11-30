"""Tests for data models."""

from datetime import UTC, datetime, timedelta

import pytest

from log_monitor.models import Chunk, ChunkSummary, DeduplicatedEpisode, Episode, LogEvent


class TestLogEvent:
    """Test LogEvent model."""

    def test_create_log_event(self) -> None:
        """Can create a LogEvent with all fields."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC),
            container="nginx",
            level="ERROR",
            message="Connection refused",
            raw_lines=["2025-11-29T10:00:00Z ERROR Connection refused"],
        )

        assert event.container == "nginx"
        assert event.level == "ERROR"
        assert event.message == "Connection refused"
        assert len(event.raw_lines) == 1

    def test_log_event_with_multiline(self) -> None:
        """LogEvent can hold multi-line messages."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC),
            container="app",
            level="ERROR",
            message="Exception occurred\n  at function()\n  at main()",
            raw_lines=[
                "2025-11-29T10:00:00Z ERROR Exception occurred",
                "  at function()",
                "  at main()",
            ],
        )

        assert len(event.raw_lines) == 3
        assert "at function()" in event.message


class TestEpisode:
    """Test Episode model."""

    def test_create_episode(self) -> None:
        """Can create an Episode with events."""
        events = [
            LogEvent(
                timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC),
                container="app",
                level="INFO",
                message="Starting",
                raw_lines=["line1"],
            ),
            LogEvent(
                timestamp=datetime(2025, 11, 29, 10, 0, 5, tzinfo=UTC),
                container="app",
                level="INFO",
                message="Ready",
                raw_lines=["line2"],
            ),
        ]

        episode = Episode(
            events=events,
            start_time=events[0].timestamp,
            end_time=events[-1].timestamp,
            container="app",
        )

        assert len(episode.events) == 2
        assert episode.container == "app"

    def test_episode_event_count(self) -> None:
        """Episode tracks event count."""
        events = [
            LogEvent(
                timestamp=datetime(2025, 11, 29, 10, 0, i, tzinfo=UTC),
                container="app",
                level="INFO",
                message=f"Event {i}",
                raw_lines=[f"line{i}"],
            )
            for i in range(5)
        ]

        episode = Episode(
            events=events,
            start_time=events[0].timestamp,
            end_time=events[-1].timestamp,
            container="app",
        )

        assert episode.event_count == 5


class TestChunk:
    """Test Chunk model."""

    def test_create_chunk(self) -> None:
        """Can create a Chunk with episodes."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC),
            container="app",
            level="INFO",
            message="Test",
            raw_lines=["line"],
        )
        episode = Episode(
            events=[event],
            start_time=event.timestamp,
            end_time=event.timestamp,
            container="app",
        )

        chunk = Chunk(episodes=[episode], estimated_tokens=100)

        assert len(chunk.episodes) == 1
        assert chunk.estimated_tokens == 100


class TestChunkSummary:
    """Test ChunkSummary model."""

    def test_create_chunk_summary(self) -> None:
        """Can create a ChunkSummary."""
        summary = ChunkSummary(
            summary="System running normally",
            incidents=[{"type": "error", "message": "Connection timeout"}],
            warnings=[{"type": "warn", "message": "High memory"}],
            notable_successes=[{"type": "recovery", "message": "Reconnected"}],
        )

        assert summary.summary == "System running normally"
        assert len(summary.incidents) == 1
        assert len(summary.warnings) == 1


class TestDeduplicatedEpisode:
    """Test deduplicated episode model."""

    @pytest.fixture
    def make_episode(self):
        """Factory for creating test episodes."""
        from datetime import UTC, datetime, timedelta

        def _make(minutes_offset: int = 0, container: str = "app") -> Episode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            start = base + timedelta(minutes=minutes_offset)
            end = start + timedelta(seconds=30)
            event = LogEvent(
                timestamp=start,
                container=container,
                level="ERROR",
                message="test error",
                raw_lines=["test"],
            )
            return Episode(
                events=[event],
                start_time=start,
                end_time=end,
                container=container,
            )

        return _make

    def test_from_single_creates_wrapper(self, make_episode) -> None:
        """Single episode creates deduplicated wrapper with count 1."""
        episode = make_episode()

        deduped = DeduplicatedEpisode.from_single(episode)

        assert deduped.occurrence_count == 1
        assert deduped.representative is episode
        assert deduped.first_occurrence == episode.start_time
        assert deduped.last_occurrence == episode.end_time

    def test_container_property_delegates(self, make_episode) -> None:
        """Container property delegates to representative."""
        episode = make_episode(container="nginx")

        deduped = DeduplicatedEpisode.from_single(episode)

        assert deduped.container == "nginx"

    def test_events_property_delegates(self, make_episode) -> None:
        """Events property delegates to representative."""
        episode = make_episode()

        deduped = DeduplicatedEpisode.from_single(episode)

        assert deduped.events == episode.events

    def test_is_duplicate_property(self, make_episode) -> None:
        """is_duplicate returns True when count > 1."""
        episode = make_episode()
        single = DeduplicatedEpisode.from_single(episode)

        assert single.is_duplicate is False

        grouped = DeduplicatedEpisode(
            representative=episode,
            occurrence_count=5,
            first_occurrence=episode.start_time,
            last_occurrence=episode.end_time,
        )
        assert grouped.is_duplicate is True
