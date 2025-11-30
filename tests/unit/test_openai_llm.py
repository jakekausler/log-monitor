"""Tests for OpenAI LLM client."""

import json
from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import LLMConfig
from log_monitor.llm.openai import OpenAIClient, DAILY_JSON_SYSTEM_PROMPT
from log_monitor.models import ChunkSummary


class TestOpenAIClientJsonOutput:
    """Tests for JSON output support."""

    @pytest.fixture
    def config(self):
        """Create LLM config."""
        return LLMConfig(
            provider="openai",
            model="gpt-4o-mini",
            temperature=0.3,
            max_chunk_summary_tokens=500,
            max_daily_summary_tokens=2000,
            api_key="sk-test",
        )

    def test_json_daily_prompt_exists(self):
        """JSON daily summary prompt is defined."""
        assert DAILY_JSON_SYSTEM_PROMPT is not None
        assert "JSON" in DAILY_JSON_SYSTEM_PROMPT

    def test_create_daily_summary_json_format(self, config):
        """create_daily_summary returns dict when output_format='json'."""
        client = OpenAIClient(config)

        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = json.dumps({
            "summary": "All systems operational",
            "top_incidents": [],
            "warnings": [],
            "notable_recoveries": [],
            "patterns": [],
            "investigation_suggestions": [],
        })

        with patch.object(client._client.chat.completions, "create", return_value=mock_response):
            result = client.create_daily_summary(
                chunk_summaries=[ChunkSummary(summary="Test", incidents=[], warnings=[], notable_successes=[])],
                date="2025-11-30",
                output_format="json",
            )

        assert isinstance(result, dict)
        assert "summary" in result


class TestSourceLinkingPrompts:
    """Tests for source linking enforcement in prompts."""

    def test_chunk_prompt_emphasizes_container_field(self):
        """Chunk system prompt requires container field."""
        from log_monitor.llm.openai import CHUNK_SYSTEM_PROMPT

        assert "container" in CHUNK_SYSTEM_PROMPT.lower()
        # Should mention it's required/important
        assert any(word in CHUNK_SYSTEM_PROMPT.lower() for word in ["must", "required", "always", "important"])

    def test_daily_prompt_emphasizes_source_linking(self):
        """Daily prompts emphasize source linking."""
        from log_monitor.llm.openai import DAILY_SYSTEM_PROMPT, DAILY_JSON_SYSTEM_PROMPT

        # Markdown prompt should mention source prefixing
        assert "source" in DAILY_SYSTEM_PROMPT.lower() or "container" in DAILY_SYSTEM_PROMPT.lower()

        # JSON prompt should require container field
        assert "container" in DAILY_JSON_SYSTEM_PROMPT.lower()
