"""End-to-end integration tests."""

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import (
    Config,
    DockerConfig,
    ContainersConfig,
    FiltersConfig,
    ProcessingConfig,
    EpisodeConfig,
    ChunkingConfig,
    LLMConfig,
    OutputConfig,
)
from log_monitor.models import ChunkSummary
from log_monitor.processing import LogParser, LogFilter, EpisodeBuilder, Chunker
from log_monitor.summarizer import Summarizer
from log_monitor.output.markdown import MarkdownWriter


class TestEndToEndPipeline:
    """Test complete log processing pipeline."""

    @pytest.fixture
    def sample_logs(self) -> list[tuple[str, str]]:
        """Load sample logs as (container, line) tuples."""
        fixture_path = Path(__file__).parent.parent / "fixtures" / "sample_logs.txt"
        lines = fixture_path.read_text().strip().split("\n")
        return [("test-app", line) for line in lines if line.strip()]

    @pytest.fixture
    def config(self, tmp_path: Path) -> Config:
        """Create config for testing."""
        return Config(
            docker=DockerConfig(
                containers=ContainersConfig(include=[], exclude=[])
            ),
            filters=FiltersConfig(
                min_level="INFO",
                exclude_patterns=["health.?check"],
            ),
            processing=ProcessingConfig(
                episode=EpisodeConfig(
                    time_gap_minutes=5,
                    max_events_per_episode=100,
                ),
                chunking=ChunkingConfig(
                    max_tokens_per_chunk=4000,
                    overlap_events=2,
                ),
            ),
            llm=LLMConfig(
                provider="openai",
                model="gpt-4o-mini",
                temperature=0.3,
                max_chunk_summary_tokens=500,
                max_daily_summary_tokens=2000,
                api_key="sk-test",
            ),
            output=OutputConfig(
                directory=str(tmp_path / "summaries"),
                filename_format="{date}-summary.md",
            ),
        )

    @pytest.fixture
    def mock_llm_client(self) -> MagicMock:
        """Create mock LLM client."""
        client = MagicMock()

        client.summarize_chunk.return_value = ChunkSummary(
            summary="Application experienced database connectivity issues but recovered.",
            incidents=[
                {"type": "error", "message": "Database connection failed"},
                {"type": "error", "message": "Upstream timeout"},
            ],
            warnings=[
                {"type": "warning", "message": "High memory usage at 85%"},
            ],
            notable_successes=[
                {"type": "recovery", "message": "Database connection restored"},
            ],
        )

        client.create_daily_summary.return_value = """# Daily Summary

## 🔴 Top Incidents
- Database connection failure with successful recovery
- Upstream timeout causing fallback to cached data

## ⚠️ Warnings
- High memory usage (85%)

## ✅ Notable Recoveries
- Database connection restored after retry

## 🟢 Overall Health
System experienced some issues but recovered gracefully.
"""
        return client

    def test_full_pipeline_parsing(self, sample_logs: list[tuple[str, str]]) -> None:
        """Parse sample logs into structured events."""
        parser = LogParser()

        events = parser.parse(sample_logs)

        assert len(events) > 0
        # Should have reconstructed the multi-line stack trace
        stack_trace_events = [e for e in events if "at connectToDatabase" in e.message]
        assert len(stack_trace_events) == 1
        assert len(stack_trace_events[0].raw_lines) == 4  # Error line + 3 stack lines

    def test_full_pipeline_filtering(
        self, sample_logs: list[tuple[str, str]], config: Config
    ) -> None:
        """Filter removes health checks and DEBUG logs."""
        parser = LogParser()
        filter = LogFilter(config.filters)

        events = parser.parse(sample_logs)
        filtered = filter.apply(events)

        # Should filter out DEBUG logs and health check
        messages = [e.message for e in filtered]
        assert not any("health check" in m.lower() for m in messages)
        assert not any(e.level == "DEBUG" for e in filtered)

    def test_full_pipeline_episodes(
        self, sample_logs: list[tuple[str, str]], config: Config
    ) -> None:
        """Group events into episodes."""
        parser = LogParser()
        filter = LogFilter(config.filters)
        episode_builder = EpisodeBuilder(config.processing.episode)

        events = parser.parse(sample_logs)
        filtered = filter.apply(events)
        episodes = episode_builder.build(filtered)

        assert len(episodes) >= 1
        # All events should be from same container
        for ep in episodes:
            assert ep.container == "test-app"

    def test_full_pipeline_chunking(
        self, sample_logs: list[tuple[str, str]], config: Config
    ) -> None:
        """Chunk episodes for LLM processing."""
        parser = LogParser()
        filter = LogFilter(config.filters)
        episode_builder = EpisodeBuilder(config.processing.episode)
        chunker = Chunker(config.processing.chunking)

        events = parser.parse(sample_logs)
        filtered = filter.apply(events)
        episodes = episode_builder.build(filtered)
        chunks = chunker.chunk(episodes)

        assert len(chunks) >= 1
        for chunk in chunks:
            assert chunk.estimated_tokens > 0
            assert chunk.estimated_tokens <= config.processing.chunking.max_tokens_per_chunk + 1000

    def test_full_pipeline_summarization(
        self,
        sample_logs: list[tuple[str, str]],
        config: Config,
        mock_llm_client: MagicMock,
    ) -> None:
        """Summarize chunks with mocked LLM."""
        parser = LogParser()
        filter = LogFilter(config.filters)
        episode_builder = EpisodeBuilder(config.processing.episode)
        chunker = Chunker(config.processing.chunking)
        summarizer = Summarizer(mock_llm_client)

        events = parser.parse(sample_logs)
        filtered = filter.apply(events)
        episodes = episode_builder.build(filtered)
        chunks = chunker.chunk(episodes)
        summary = summarizer.summarize(chunks, "2025-11-29")

        assert "Daily Summary" in summary
        assert mock_llm_client.summarize_chunk.called
        assert mock_llm_client.create_daily_summary.called

    def test_full_pipeline_output(
        self,
        sample_logs: list[tuple[str, str]],
        config: Config,
        mock_llm_client: MagicMock,
        tmp_path: Path,
    ) -> None:
        """Full pipeline produces output file."""
        parser = LogParser()
        filter = LogFilter(config.filters)
        episode_builder = EpisodeBuilder(config.processing.episode)
        chunker = Chunker(config.processing.chunking)
        summarizer = Summarizer(mock_llm_client)
        writer = MarkdownWriter(config.output)

        events = parser.parse(sample_logs)
        filtered = filter.apply(events)
        episodes = episode_builder.build(filtered)
        chunks = chunker.chunk(episodes)
        summary = summarizer.summarize(chunks, "2025-11-29")

        start_time = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
        end_time = datetime(2025, 11, 29, 11, 0, 0, tzinfo=timezone.utc)

        output_path = writer.write(
            content=summary,
            date="2025-11-29",
            start_time=start_time,
            end_time=end_time,
            containers=["test-app"],
            event_count=len(filtered),
        )

        assert output_path.exists()
        content = output_path.read_text()
        assert "Homelab Log Summary" in content
        assert "2025-11-29" in content
        assert "test-app" in content
        assert "Daily Summary" in content
