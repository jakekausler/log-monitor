# Stage 4: LLM Integration

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Implement LLM abstraction layer, OpenAI client, and summarization orchestrator.

**Success Criteria:** Can generate chunk summaries and daily summary via OpenAI API.

---

## Task 4.1: Create LLM Interface

**Files:**
- Create: `src/log_monitor/llm/__init__.py`
- Create: `src/log_monitor/llm/base.py`

**Step 1: Create llm directory**

```bash
mkdir -p src/log_monitor/llm
```

**Step 2: Write abstract interface**

Write to `src/log_monitor/llm/__init__.py`:

```python
"""LLM client abstraction."""

from log_monitor.llm.base import LLMClient

__all__ = ["LLMClient"]
```

Write to `src/log_monitor/llm/base.py`:

```python
"""Abstract base class for LLM clients."""

from abc import ABC, abstractmethod

from log_monitor.models import Chunk, ChunkSummary


class LLMClient(ABC):
    """Abstract interface for LLM providers.

    Implementations handle provider-specific API calls
    while maintaining consistent interface.
    """

    @abstractmethod
    def summarize_chunk(self, chunk: Chunk) -> ChunkSummary:
        """Generate summary for a single chunk.

        Args:
            chunk: Chunk of episodes to summarize.

        Returns:
            Structured summary of the chunk.
        """
        pass

    @abstractmethod
    def create_daily_summary(
        self,
        chunk_summaries: list[ChunkSummary],
        date: str,
    ) -> str:
        """Generate final daily summary from chunk summaries.

        Args:
            chunk_summaries: List of chunk summaries.
            date: Date being summarized (YYYY-MM-DD).

        Returns:
            Markdown-formatted daily summary.
        """
        pass
```

**Step 3: Commit**

```bash
git add src/log_monitor/llm/
git commit -m "feat: add abstract LLMClient interface"
```

---

## Task 4.2: Implement OpenAI Client

**Files:**
- Create: `src/log_monitor/llm/openai.py`
- Create: `tests/unit/test_openai_client.py`

**Step 1: Write the failing test**

Write to `tests/unit/test_openai_client.py`:

```python
"""Tests for OpenAI LLM client."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import LLMConfig
from log_monitor.models import LogEvent, Episode, Chunk, ChunkSummary
from log_monitor.llm.openai import OpenAIClient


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
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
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
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "summary": "Connection issues with upstream server.",
                        "incidents": [{"type": "error", "message": "Connection refused"}],
                        "warnings": [],
                        "notable_successes": [],
                    })
                }
            }]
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
            mock_response.choices[0].message.content = json.dumps({
                "summary": "Connection issues with upstream server.",
                "incidents": [{"type": "error", "message": "Connection refused"}],
                "warnings": [],
                "notable_successes": [],
            })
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
            mock_response.choices[0].message.content = """# Daily Summary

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
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_openai_client.py -v
```

Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write OpenAI client implementation**

Write to `src/log_monitor/llm/openai.py`:

```python
"""OpenAI LLM client implementation."""

import json
import logging

import openai

from log_monitor.config import LLMConfig
from log_monitor.llm.base import LLMClient
from log_monitor.models import Chunk, ChunkSummary


logger = logging.getLogger(__name__)


CHUNK_SYSTEM_PROMPT = """You are a senior SRE analyzing homelab logs. Your task is to summarize a chunk of log events.

Analyze the logs and provide:
1. A brief summary (2-3 sentences) of what happened
2. Any incidents (errors, failures, crashes)
3. Any warnings or degradations
4. Notable successes (recoveries, successful operations)

Focus on:
- Root causes, not just symptoms
- Patterns and correlations
- Actionable insights

Respond with valid JSON in this exact format:
{
    "summary": "Brief overview of events",
    "incidents": [{"type": "error|failure|crash", "message": "description", "container": "name"}],
    "warnings": [{"type": "warning|degradation", "message": "description", "container": "name"}],
    "notable_successes": [{"type": "recovery|success", "message": "description", "container": "name"}]
}"""

DAILY_SYSTEM_PROMPT = """You are a senior SRE creating a daily intelligence report for a homelab.

Based on the chunk summaries provided, create a comprehensive daily report in Markdown format.

Include these sections:
- 🔴 **Top Incidents**: Critical errors requiring attention
- ⚠️ **Warnings & Degradations**: Issues to monitor
- ✅ **Notable Recoveries**: Systems that recovered from issues
- 📈 **Patterns & Trends**: Recurring themes or correlations
- 🧠 **Investigation Suggestions**: What to look into
- 🟢 **Overall System Health**: Brief assessment

Be concise and actionable. Focus on what needs attention."""


class OpenAIClient(LLMClient):
    """OpenAI API client for log summarization."""

    def __init__(self, config: LLMConfig) -> None:
        """Initialize OpenAI client.

        Args:
            config: LLM configuration with API key.
        """
        self.config = config
        self._client = openai.OpenAI(api_key=config.api_key)

    def summarize_chunk(self, chunk: Chunk) -> ChunkSummary:
        """Generate summary for a single chunk.

        Args:
            chunk: Chunk of episodes to summarize.

        Returns:
            Structured summary of the chunk.
        """
        formatted_logs = self._format_chunk(chunk)

        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=[
                {"role": "system", "content": CHUNK_SYSTEM_PROMPT},
                {"role": "user", "content": f"Analyze these logs:\n\n{formatted_logs}"},
            ],
            temperature=self.config.temperature,
            max_tokens=self.config.max_chunk_summary_tokens,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        if content is None:
            content = "{}"

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            logger.warning("Failed to parse LLM response as JSON: %s", content)
            data = {
                "summary": content,
                "incidents": [],
                "warnings": [],
                "notable_successes": [],
            }

        return ChunkSummary(
            summary=data.get("summary", ""),
            incidents=data.get("incidents", []),
            warnings=data.get("warnings", []),
            notable_successes=data.get("notable_successes", []),
        )

    def create_daily_summary(
        self,
        chunk_summaries: list[ChunkSummary],
        date: str,
    ) -> str:
        """Generate final daily summary from chunk summaries.

        Args:
            chunk_summaries: List of chunk summaries.
            date: Date being summarized (YYYY-MM-DD).

        Returns:
            Markdown-formatted daily summary.
        """
        formatted_summaries = self._format_chunk_summaries(chunk_summaries)

        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=[
                {"role": "system", "content": DAILY_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Create a daily report for {date}:\n\n{formatted_summaries}",
                },
            ],
            temperature=self.config.temperature,
            max_tokens=self.config.max_daily_summary_tokens,
        )

        content = response.choices[0].message.content
        return content if content else ""

    def _format_chunk(self, chunk: Chunk) -> str:
        """Format chunk for LLM prompt."""
        lines = []
        for episode in chunk.episodes:
            lines.append(f"--- Episode ({episode.container}) ---")
            for event in episode.events:
                lines.append(
                    f"[{event.timestamp.strftime('%H:%M:%S')}] "
                    f"[{event.level}] {event.message}"
                )
            lines.append("")
        return "\n".join(lines)

    def _format_chunk_summaries(self, summaries: list[ChunkSummary]) -> str:
        """Format chunk summaries for daily summary prompt."""
        lines = []
        for i, summary in enumerate(summaries, 1):
            lines.append(f"## Chunk {i}")
            lines.append(f"**Summary:** {summary.summary}")

            if summary.incidents:
                lines.append("**Incidents:**")
                for inc in summary.incidents:
                    lines.append(f"  - {inc.get('message', str(inc))}")

            if summary.warnings:
                lines.append("**Warnings:**")
                for warn in summary.warnings:
                    lines.append(f"  - {warn.get('message', str(warn))}")

            if summary.notable_successes:
                lines.append("**Successes:**")
                for success in summary.notable_successes:
                    lines.append(f"  - {success.get('message', str(success))}")

            lines.append("")

        return "\n".join(lines)
```

**Step 4: Update llm __init__.py**

Update `src/log_monitor/llm/__init__.py`:

```python
"""LLM client abstraction."""

from log_monitor.llm.base import LLMClient
from log_monitor.llm.openai import OpenAIClient

__all__ = ["LLMClient", "OpenAIClient"]
```

**Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_openai_client.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/llm/ tests/unit/test_openai_client.py
git commit -m "feat: add OpenAI client for log summarization"
```

---

## Task 4.3: Implement Summarization Orchestrator

**Files:**
- Create: `src/log_monitor/summarizer.py`
- Create: `tests/unit/test_summarizer.py`

**Step 1: Write the failing test**

Write to `tests/unit/test_summarizer.py`:

```python
"""Tests for summarization orchestrator."""

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from log_monitor.models import LogEvent, Episode, Chunk, ChunkSummary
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
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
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
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_summarizer.py -v
```

Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write summarizer implementation**

Write to `src/log_monitor/summarizer.py`:

```python
"""Summarization orchestrator."""

import logging

from log_monitor.llm.base import LLMClient
from log_monitor.models import Chunk, ChunkSummary


logger = logging.getLogger(__name__)


class Summarizer:
    """Orchestrates the multi-pass LLM summarization.

    1. Summarize each chunk independently
    2. Combine chunk summaries into daily summary
    """

    def __init__(self, llm_client: LLMClient) -> None:
        """Initialize summarizer.

        Args:
            llm_client: LLM client for generating summaries.
        """
        self.llm = llm_client

    def summarize(self, chunks: list[Chunk], date: str) -> str:
        """Generate daily summary from chunks.

        Args:
            chunks: List of chunks to summarize.
            date: Date being summarized (YYYY-MM-DD).

        Returns:
            Markdown-formatted daily summary.
        """
        if not chunks:
            return f"# Log Summary - {date}\n\nNo log data available for this period."

        # First pass: summarize each chunk
        chunk_summaries: list[ChunkSummary] = []
        for i, chunk in enumerate(chunks):
            logger.info(
                "Summarizing chunk %d/%d (%d events)",
                i + 1,
                len(chunks),
                chunk.total_events,
            )
            summary = self.llm.summarize_chunk(chunk)
            chunk_summaries.append(summary)

        # Second pass: create daily summary
        logger.info("Creating daily summary from %d chunk summaries", len(chunk_summaries))
        daily_summary = self.llm.create_daily_summary(chunk_summaries, date)

        return daily_summary
```

**Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_summarizer.py -v
```

Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/log_monitor/summarizer.py tests/unit/test_summarizer.py
git commit -m "feat: add summarization orchestrator"
```

---

## Stage 4 Complete Checklist

- [ ] Abstract LLMClient interface created
- [ ] OpenAIClient implementation complete
- [ ] Chunk summarization works with JSON response
- [ ] Daily summary generation works
- [ ] Summarizer orchestrates multi-pass flow
- [ ] All unit tests pass

**Next:** Proceed to [Stage 5: CLI & Output](stage-5-cli-output.md)
