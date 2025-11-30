"""Tests for summarization orchestrator."""

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from log_monitor.models import Chunk, ChunkSummary, Episode, LogEvent
from log_monitor.summarizer import Summarizer


class TestSummarizer:
    """Test summarization orchestrator."""

    @pytest.fixture
    def mock_llm_client(self) -> MagicMock:
        """Create mock LLM client."""
        client = MagicMock()

        client.summarize_chunk.return_value = ChunkSummary(
            summary="Chunk summary",
            incidents=[],
            warnings=[],
            notable_successes=[],
        )

        client.create_daily_summary.return_value = """# Daily Summary

## Top Incidents
None

## Overall Health
All systems healthy.
"""
        return client

    @pytest.fixture
    def sample_chunks(self) -> list[Chunk]:
        """Create sample chunks for testing."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC),
            container="app",
            level="INFO",
            message="Test message",
            raw_lines=["line"],
        )
        episode = Episode(
            events=[event],
            start_time=event.timestamp,
            end_time=event.timestamp,
            container="app",
        )
        return [
            Chunk(episodes=[episode], estimated_tokens=50),
            Chunk(episodes=[episode], estimated_tokens=50),
        ]

    def test_summarize_calls_llm_for_each_chunk(
        self,
        mock_llm_client: MagicMock,
        sample_chunks: list[Chunk],
    ) -> None:
        """Summarizer calls LLM for each chunk."""
        summarizer = Summarizer(mock_llm_client)

        summarizer.summarize(sample_chunks, "2025-11-29")

        assert mock_llm_client.summarize_chunk.call_count == 2

    def test_summarize_creates_daily_summary(
        self,
        mock_llm_client: MagicMock,
        sample_chunks: list[Chunk],
    ) -> None:
        """Summarizer creates final daily summary."""
        summarizer = Summarizer(mock_llm_client)

        result = summarizer.summarize(sample_chunks, "2025-11-29")

        mock_llm_client.create_daily_summary.assert_called_once()
        assert "Daily Summary" in result

    def test_summarize_passes_chunk_summaries_to_daily(
        self,
        mock_llm_client: MagicMock,
        sample_chunks: list[Chunk],
    ) -> None:
        """Daily summary receives all chunk summaries."""
        summarizer = Summarizer(mock_llm_client)

        summarizer.summarize(sample_chunks, "2025-11-29")

        call_args = mock_llm_client.create_daily_summary.call_args
        chunk_summaries = call_args[0][0]
        assert len(chunk_summaries) == 2
        assert all(isinstance(s, ChunkSummary) for s in chunk_summaries)

    def test_summarize_empty_chunks(
        self,
        mock_llm_client: MagicMock,
    ) -> None:
        """Empty chunk list returns minimal summary."""
        summarizer = Summarizer(mock_llm_client)

        result = summarizer.summarize([], "2025-11-29")

        assert "No log data" in result or result == ""
        mock_llm_client.summarize_chunk.assert_not_called()


class TestSummarizerOutputFormat:
    """Tests for output format support."""

    @pytest.fixture
    def mock_llm(self) -> MagicMock:
        """Create mock LLM client."""
        llm = MagicMock()
        llm.summarize_chunk.return_value = ChunkSummary(
            summary="Test summary",
            incidents=[],
            warnings=[],
            notable_successes=[],
        )
        return llm

    @pytest.fixture
    def sample_chunk(self) -> Chunk:
        """Create sample chunk."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 30, 10, 0, 0, tzinfo=UTC),
            container="nginx",
            level="ERROR",
            message="Connection refused",
            raw_lines=["line"],
        )
        episode = Episode(
            events=[event],
            start_time=event.timestamp,
            end_time=event.timestamp,
            container="nginx",
        )
        return Chunk(episodes=[episode], estimated_tokens=100)

    def test_summarize_returns_string_for_markdown(
        self,
        mock_llm: MagicMock,
        sample_chunk: Chunk,
    ) -> None:
        """summarize() returns string when output_format='markdown'."""
        mock_llm.create_daily_summary.return_value = "# Daily Summary\n\nAll good."

        summarizer = Summarizer(mock_llm)
        result = summarizer.summarize([sample_chunk], "2025-11-30", output_format="markdown")

        assert isinstance(result, str)
        mock_llm.create_daily_summary.assert_called_once()

    def test_summarize_returns_dict_for_json(
        self,
        mock_llm: MagicMock,
        sample_chunk: Chunk,
    ) -> None:
        """summarize() returns dict when output_format='json'."""
        mock_llm.create_daily_summary.return_value = {
            "summary": "All good",
            "top_incidents": [],
        }

        summarizer = Summarizer(mock_llm)
        result = summarizer.summarize([sample_chunk], "2025-11-30", output_format="json")

        assert isinstance(result, dict)
        mock_llm.create_daily_summary.assert_called_with(
            [ChunkSummary(summary="Test summary", incidents=[], warnings=[], notable_successes=[])],
            "2025-11-30",
            output_format="json",
        )
