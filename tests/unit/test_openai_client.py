"""Tests for OpenAI LLM client."""

import json
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import LLMConfig
from log_monitor.llm.openai import OpenAIClient
from log_monitor.models import Chunk, ChunkSummary, Episode, LogEvent


class TestOpenAIClient:
    """Test OpenAI client functionality."""

    @pytest.fixture
    def llm_config(self) -> LLMConfig:
        """Create LLM config for testing."""
        return LLMConfig(
            provider="openai",
            model="gpt-4o-mini",
            temperature=0.3,
            max_chunk_summary_tokens=500,
            max_daily_summary_tokens=2000,
            api_key="sk-test-key",
        )

    @pytest.fixture
    def sample_chunk(self) -> Chunk:
        """Create sample chunk for testing."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC),
            container="nginx",
            level="ERROR",
            message="Connection refused to upstream",
            raw_lines=["2025-11-29T10:00:00Z ERROR Connection refused"],
        )
        episode = Episode(
            events=[event],
            start_time=event.timestamp,
            end_time=event.timestamp,
            container="nginx",
        )
        return Chunk(episodes=[episode], estimated_tokens=50)

    @pytest.fixture
    def mock_openai_response(self) -> dict:
        """Mock OpenAI API response."""
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "Connection issues with upstream server.",
                                "incidents": [{"type": "error", "message": "Connection refused"}],
                                "warnings": [],
                                "notable_successes": [],
                            }
                        )
                    }
                }
            ]
        }

    def test_summarize_chunk_returns_chunk_summary(
        self,
        llm_config: LLMConfig,
        sample_chunk: Chunk,
        mock_openai_response: dict,
    ) -> None:
        """summarize_chunk returns properly structured ChunkSummary."""
        with patch("openai.OpenAI") as mock_openai_class:
            mock_client = MagicMock()
            mock_openai_class.return_value = mock_client

            mock_response = MagicMock()
            mock_response.choices = [MagicMock()]
            mock_response.choices[0].message.content = json.dumps(
                {
                    "summary": "Connection issues with upstream server.",
                    "incidents": [{"type": "error", "message": "Connection refused"}],
                    "warnings": [],
                    "notable_successes": [],
                }
            )
            mock_client.chat.completions.create.return_value = mock_response

            client = OpenAIClient(llm_config)
            result = client.summarize_chunk(sample_chunk)

        assert isinstance(result, ChunkSummary)
        assert "Connection issues" in result.summary
        assert len(result.incidents) == 1

    def test_create_daily_summary_returns_markdown(
        self,
        llm_config: LLMConfig,
    ) -> None:
        """create_daily_summary returns markdown string."""
        chunk_summaries = [
            ChunkSummary(
                summary="First chunk summary",
                incidents=[],
                warnings=[],
                notable_successes=[],
            ),
            ChunkSummary(
                summary="Second chunk summary",
                incidents=[{"type": "error", "msg": "test"}],
                warnings=[],
                notable_successes=[],
            ),
        ]

        with patch("openai.OpenAI") as mock_openai_class:
            mock_client = MagicMock()
            mock_openai_class.return_value = mock_client

            mock_response = MagicMock()
            mock_response.choices = [MagicMock()]
            mock_response.choices[
                0
            ].message.content = """# Daily Summary

## Top Incidents
- Test error occurred

## Overall Health
System mostly healthy with minor issues.
"""
            mock_client.chat.completions.create.return_value = mock_response

            client = OpenAIClient(llm_config)
            result = client.create_daily_summary(chunk_summaries, "2025-11-29")

        assert isinstance(result, str)
        assert "Daily Summary" in result or "Incidents" in result

    def test_formats_chunk_for_prompt(
        self,
        llm_config: LLMConfig,
        sample_chunk: Chunk,
    ) -> None:
        """Chunk is properly formatted for LLM prompt."""
        with patch("openai.OpenAI"):
            client = OpenAIClient(llm_config)
            formatted = client._format_chunk(sample_chunk)

        assert "nginx" in formatted
        assert "ERROR" in formatted
        assert "Connection refused" in formatted
