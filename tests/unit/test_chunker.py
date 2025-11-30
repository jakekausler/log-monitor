"""Tests for token-safe chunking."""

from datetime import UTC, datetime, timedelta

import pytest

from log_monitor.config import ChunkingConfig
from log_monitor.models import Episode, LogEvent
from log_monitor.processing.chunker import Chunker


class TestChunker:
    """Test chunking functionality."""

    @pytest.fixture
    def config(self) -> ChunkingConfig:
        """Create chunking config for testing."""
        return ChunkingConfig(max_tokens_per_chunk=1000, overlap_events=2)

    @pytest.fixture
    def make_episode(self):
        """Factory for creating test episodes."""

        def _make(
            event_count: int,
            container: str = "app",
            message_size: int = 50,
        ) -> Episode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            events = []
            for i in range(event_count):
                msg = "x" * message_size
                events.append(
                    LogEvent(
                        timestamp=base + timedelta(seconds=i),
                        container=container,
                        level="INFO",
                        message=msg,
                        raw_lines=[f"timestamp INFO {msg}"],
                    )
                )
            return Episode(
                events=events,
                start_time=events[0].timestamp,
                end_time=events[-1].timestamp,
                container=container,
            )

        return _make

    def test_single_episode_fits_in_chunk(self, config: ChunkingConfig, make_episode) -> None:
        """Single small episode creates single chunk."""
        chunker = Chunker(config)
        episodes = [make_episode(5)]

        chunks = chunker.chunk(episodes)

        assert len(chunks) == 1
        assert len(chunks[0].episodes) == 1

    def test_multiple_episodes_fit_in_chunk(self, config: ChunkingConfig, make_episode) -> None:
        """Multiple small episodes fit in single chunk."""
        chunker = Chunker(config)
        episodes = [make_episode(3) for _ in range(3)]

        chunks = chunker.chunk(episodes)

        # All should fit in one chunk
        assert len(chunks) == 1
        assert len(chunks[0].episodes) == 3

    def test_splits_when_exceeds_tokens(self, make_episode) -> None:
        """Creates new chunk when token limit exceeded."""
        config = ChunkingConfig(max_tokens_per_chunk=500, overlap_events=0)
        chunker = Chunker(config)

        # Create episodes with large messages
        episodes = [make_episode(10, message_size=100) for _ in range(5)]

        chunks = chunker.chunk(episodes)

        # Should be split into multiple chunks
        assert len(chunks) > 1
        for chunk in chunks:
            assert chunk.estimated_tokens <= 500 or len(chunk.episodes) == 1

    def test_never_splits_episode(self, make_episode) -> None:
        """Episodes are never split across chunks."""
        config = ChunkingConfig(max_tokens_per_chunk=100, overlap_events=0)
        chunker = Chunker(config)

        # Single large episode
        episodes = [make_episode(20, message_size=50)]

        chunks = chunker.chunk(episodes)

        # Even though it exceeds limit, episode stays whole
        assert len(chunks) == 1
        assert chunks[0].episodes[0].event_count == 20

    def test_tracks_estimated_tokens(self, config: ChunkingConfig, make_episode) -> None:
        """Chunks have estimated token counts."""
        chunker = Chunker(config)
        episodes = [make_episode(5)]

        chunks = chunker.chunk(episodes)

        assert chunks[0].estimated_tokens > 0

    def test_empty_input(self, config: ChunkingConfig) -> None:
        """Empty input returns empty list."""
        chunker = Chunker(config)

        chunks = chunker.chunk([])

        assert chunks == []
