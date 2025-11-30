# Phase 2: Output Improvements Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add structured JSON output format and enforce source linking in all outputs.

**Architecture:** Create a new JsonWriter class parallel to MarkdownWriter. Modify LLM prompts to enforce source linking and support JSON daily summaries when requested. Add `--format` CLI option.

**Tech Stack:** Python stdlib json, existing output module structure

**Prerequisites:** Phase 1 (config foundation) should be complete.

---

## Task 1: JSON Output Models

**Files:**
- Create: `src/log_monitor/output/json.py`
- Test: `tests/unit/test_json_output.py`

**Step 1: Write the failing test for JSON report structure**

```python
# tests/unit/test_json_output.py
"""Tests for JSON output module."""

import json
from datetime import datetime, UTC
from pathlib import Path

import pytest

from log_monitor.output.json import JsonWriter
from log_monitor.config import OutputConfig


class TestJsonWriter:
    """Tests for JsonWriter class."""

    @pytest.fixture
    def config(self, tmp_path):
        """Create output config."""
        return OutputConfig(
            directory=str(tmp_path),
            filename_format="{date}-summary.json",
        )

    @pytest.fixture
    def writer(self, config):
        """Create JsonWriter instance."""
        return JsonWriter(config)

    def test_write_creates_json_file(self, writer, tmp_path):
        """write() creates a valid JSON file."""
        content = {
            "summary": "Test summary",
            "top_incidents": [],
            "warnings": [],
            "notable_recoveries": [],
            "patterns": [],
            "investigation_suggestions": [],
        }
        start_time = datetime(2025, 11, 30, 0, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 23, 59, 59, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=["nginx", "postgres"],
            event_count=100,
        )

        assert path.exists()
        assert path.suffix == ".json"

        data = json.loads(path.read_text())
        assert data["report_date"] == "2025-11-30"
        assert data["summary"] == "Test summary"
        assert data["containers_monitored"] == ["nginx", "postgres"]
        assert data["total_events"] == 100
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_json_output.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'log_monitor.output.json'`

**Step 3: Write minimal implementation**

```python
# src/log_monitor/output/json.py
"""JSON report output."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from log_monitor.config import OutputConfig


class JsonWriter:
    """Writes summary reports as JSON files."""

    def __init__(self, config: OutputConfig) -> None:
        """Initialize JSON writer.

        Args:
            config: Output configuration.
        """
        self.config = config

    def write(
        self,
        content: dict[str, Any],
        date: str,
        start_time: datetime,
        end_time: datetime,
        containers: list[str],
        event_count: int,
    ) -> Path:
        """Write summary to JSON file.

        Args:
            content: LLM-generated summary content as dict.
            date: Date being summarized (YYYY-MM-DD).
            start_time: Start of time window.
            end_time: End of time window.
            containers: List of monitored containers.
            event_count: Total events processed.

        Returns:
            Path to written file.
        """
        # Ensure output directory exists
        output_dir = Path(self.config.directory)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Generate filename (change extension to .json)
        base_filename = self.config.filename_format.format(date=date)
        if base_filename.endswith(".md"):
            base_filename = base_filename[:-3] + ".json"
        elif not base_filename.endswith(".json"):
            base_filename += ".json"
        output_path = output_dir / base_filename

        # Build report structure
        report = self._build_report(
            content=content,
            date=date,
            start_time=start_time,
            end_time=end_time,
            containers=containers,
            event_count=event_count,
        )

        # Write file
        output_path.write_text(json.dumps(report, indent=2, default=str))

        return output_path

    def _build_report(
        self,
        content: dict[str, Any],
        date: str,
        start_time: datetime,
        end_time: datetime,
        containers: list[str],
        event_count: int,
    ) -> dict[str, Any]:
        """Build complete report structure."""
        return {
            "report_date": date,
            "time_window": {
                "start": start_time.isoformat(),
                "end": end_time.isoformat(),
            },
            "containers_monitored": containers,
            "total_events": event_count,
            "generated_at": datetime.now(UTC).isoformat(),
            **content,
        }
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_json_output.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/output/json.py tests/unit/test_json_output.py
git commit -m "feat: add JsonWriter for structured output"
```

---

## Task 2: JSON Output Additional Tests

**Files:**
- Modify: `tests/unit/test_json_output.py`

**Step 1: Add more test coverage**

Add to `tests/unit/test_json_output.py`:

```python
    def test_write_includes_time_window(self, writer, tmp_path):
        """Report includes time window information."""
        content = {"summary": "Test", "top_incidents": []}
        start_time = datetime(2025, 11, 30, 8, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 20, 0, 0, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=[],
            event_count=0,
        )

        data = json.loads(path.read_text())
        assert "time_window" in data
        assert data["time_window"]["start"] == "2025-11-30T08:00:00+00:00"
        assert data["time_window"]["end"] == "2025-11-30T20:00:00+00:00"

    def test_write_includes_incidents_with_sources(self, writer, tmp_path):
        """Incidents include container/source information."""
        content = {
            "summary": "Database issues detected",
            "top_incidents": [
                {"type": "error", "message": "Connection refused", "container": "postgres", "severity": "critical"},
                {"type": "error", "message": "OOM killed", "container": "redis", "severity": "high"},
            ],
            "warnings": [],
            "notable_recoveries": [],
            "patterns": [],
            "investigation_suggestions": [],
        }
        start_time = datetime(2025, 11, 30, 0, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 23, 59, 59, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=["postgres", "redis"],
            event_count=50,
        )

        data = json.loads(path.read_text())
        assert len(data["top_incidents"]) == 2
        assert data["top_incidents"][0]["container"] == "postgres"
        assert data["top_incidents"][1]["container"] == "redis"

    def test_write_includes_generated_timestamp(self, writer, tmp_path):
        """Report includes generation timestamp."""
        content = {"summary": "Test"}
        start_time = datetime(2025, 11, 30, 0, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 23, 59, 59, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=[],
            event_count=0,
        )

        data = json.loads(path.read_text())
        assert "generated_at" in data
```

**Step 2: Run tests to verify they pass**

Run: `uv run pytest tests/unit/test_json_output.py -v`
Expected: PASS (4 tests)

**Step 3: Commit**

```bash
git add tests/unit/test_json_output.py
git commit -m "test: add comprehensive JSON output tests"
```

---

## Task 3: Add Output Format Config

**Files:**
- Modify: `src/log_monitor/config.py`
- Modify: `tests/unit/test_config.py`

**Step 1: Write test for output format config**

Add to `tests/unit/test_config.py`:

```python
class TestOutputFormatConfig:
    """Tests for output format configuration."""

    def test_default_format_is_markdown(self, tmp_path, monkeypatch):
        """Default output format is markdown."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.output.format == "markdown"

    def test_json_format_configurable(self, tmp_path, monkeypatch):
        """Output format can be set to json."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
output:
  format: json
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.output.format == "json"
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestOutputFormatConfig -v`
Expected: FAIL (no format attribute)

**Step 3: Add format to OutputConfig**

Modify `src/log_monitor/config.py`:

Update `OutputConfig` dataclass:

```python
@dataclass
class OutputConfig:
    """Output configuration."""

    directory: str = "./summaries"
    filename_format: str = "{date}-homelab-summary.md"
    format: str = "markdown"  # "markdown" or "json"
```

Update `_build_config()` to include format:

```python
    # Output config
    output_data = data.get("output", {})
    output = OutputConfig(
        directory=output_data.get("directory", "./summaries"),
        filename_format=output_data.get("filename_format", "{date}-homelab-summary.md"),
        format=output_data.get("format", "markdown"),
    )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestOutputFormatConfig -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat: add output format config option"
```

---

## Task 4: JSON Daily Summary Prompt

**Files:**
- Modify: `src/log_monitor/llm/openai.py`
- Test: `tests/unit/test_openai_llm.py`

**Step 1: Write test for JSON daily summary**

Create or add to `tests/unit/test_openai_llm.py`:

```python
# tests/unit/test_openai_llm.py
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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_openai_llm.py -v`
Expected: FAIL (no DAILY_JSON_SYSTEM_PROMPT, no output_format param)

**Step 3: Add JSON prompt and output_format support**

Modify `src/log_monitor/llm/openai.py`:

Add after existing prompts:

```python
DAILY_JSON_SYSTEM_PROMPT = """You are a senior SRE creating a daily intelligence report for a homelab.

Based on the chunk summaries provided, create a comprehensive daily report.

IMPORTANT: Every incident, warning, and recovery MUST include the 'container' field with the exact source name.

Respond with valid JSON in this exact format:
{
    "summary": "Overall system health assessment (2-3 sentences)",
    "top_incidents": [
        {"type": "error|failure|crash", "message": "description", "container": "source_name", "severity": "critical|high|medium|low"}
    ],
    "warnings": [
        {"type": "warning|degradation", "message": "description", "container": "source_name"}
    ],
    "notable_recoveries": [
        {"type": "recovery|success", "message": "description", "container": "source_name"}
    ],
    "patterns": ["Pattern 1", "Pattern 2"],
    "investigation_suggestions": ["Suggestion 1", "Suggestion 2"]
}

Be concise and actionable. Focus on what needs attention."""
```

Modify `create_daily_summary` method:

```python
    def create_daily_summary(
        self,
        chunk_summaries: list[ChunkSummary],
        date: str,
        output_format: str = "markdown",
    ) -> str | dict:
        """Generate final daily summary from chunk summaries.

        Args:
            chunk_summaries: List of chunk summaries.
            date: Date being summarized (YYYY-MM-DD).
            output_format: "markdown" or "json".

        Returns:
            Markdown string or dict depending on output_format.
        """
        formatted_summaries = self._format_chunk_summaries(chunk_summaries)

        if output_format == "json":
            system_prompt = DAILY_JSON_SYSTEM_PROMPT
            response_format = {"type": "json_object"}
        else:
            system_prompt = DAILY_SYSTEM_PROMPT
            response_format = None

        create_kwargs = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": f"Create a daily report for {date}:\n\n{formatted_summaries}",
                },
            ],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_daily_summary_tokens,
        }

        if response_format:
            create_kwargs["response_format"] = response_format

        response = self._client.chat.completions.create(**create_kwargs)

        content = response.choices[0].message.content
        if content is None:
            content = "{}" if output_format == "json" else ""

        if output_format == "json":
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                logger.warning("Failed to parse JSON daily summary: %s", content)
                return {
                    "summary": content,
                    "top_incidents": [],
                    "warnings": [],
                    "notable_recoveries": [],
                    "patterns": [],
                    "investigation_suggestions": [],
                }

        return content
```

Also update `LLMClient` base class in `llm/base.py`:

```python
    @abstractmethod
    def create_daily_summary(
        self,
        chunk_summaries: list[ChunkSummary],
        date: str,
        output_format: str = "markdown",
    ) -> str | dict:
        """Generate final daily summary from chunk summaries.

        Args:
            chunk_summaries: List of chunk summaries.
            date: Date being summarized (YYYY-MM-DD).
            output_format: "markdown" or "json".

        Returns:
            Markdown string or dict depending on output_format.
        """
        pass
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_openai_llm.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/llm/openai.py src/log_monitor/llm/base.py tests/unit/test_openai_llm.py
git commit -m "feat: add JSON output format support to LLM client"
```

---

## Task 5: Update Summarizer for JSON Output

**Files:**
- Modify: `src/log_monitor/summarizer.py`
- Test: `tests/unit/test_summarizer.py`

**Step 1: Write test for summarizer JSON output**

Create or add to `tests/unit/test_summarizer.py`:

```python
# tests/unit/test_summarizer.py
"""Tests for summarizer module."""

from unittest.mock import MagicMock

import pytest

from log_monitor.models import Chunk, ChunkSummary, Episode, LogEvent
from log_monitor.summarizer import Summarizer
from datetime import datetime, UTC


class TestSummarizerOutputFormat:
    """Tests for output format support."""

    @pytest.fixture
    def mock_llm(self):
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
    def sample_chunk(self):
        """Create sample chunk."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 30, 10, 0, 0, tzinfo=UTC),
            container="nginx",
            level="ERROR",
            message="Connection refused",
        )
        episode = Episode(
            events=[event],
            start_time=event.timestamp,
            end_time=event.timestamp,
            container="nginx",
        )
        return Chunk(episodes=[episode], estimated_tokens=100)

    def test_summarize_returns_string_for_markdown(self, mock_llm, sample_chunk):
        """summarize() returns string when output_format='markdown'."""
        mock_llm.create_daily_summary.return_value = "# Daily Summary\n\nAll good."

        summarizer = Summarizer(mock_llm)
        result = summarizer.summarize([sample_chunk], "2025-11-30", output_format="markdown")

        assert isinstance(result, str)
        mock_llm.create_daily_summary.assert_called_once()

    def test_summarize_returns_dict_for_json(self, mock_llm, sample_chunk):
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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_summarizer.py -v`
Expected: FAIL (no output_format param)

**Step 3: Update Summarizer**

Modify `src/log_monitor/summarizer.py`:

```python
"""Summarization orchestrator."""

import logging
from typing import Any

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

    def summarize(
        self,
        chunks: list[Chunk],
        date: str,
        output_format: str = "markdown",
    ) -> str | dict[str, Any]:
        """Generate daily summary from chunks.

        Args:
            chunks: List of chunks to summarize.
            date: Date being summarized (YYYY-MM-DD).
            output_format: "markdown" or "json".

        Returns:
            Markdown string or dict depending on output_format.
        """
        if not chunks:
            if output_format == "json":
                return {
                    "summary": "No log data available for this period.",
                    "top_incidents": [],
                    "warnings": [],
                    "notable_recoveries": [],
                    "patterns": [],
                    "investigation_suggestions": [],
                }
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
        daily_summary = self.llm.create_daily_summary(
            chunk_summaries,
            date,
            output_format=output_format,
        )

        return daily_summary
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_summarizer.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/summarizer.py tests/unit/test_summarizer.py
git commit -m "feat: add output format support to summarizer"
```

---

## Task 6: CLI --format Option

**Files:**
- Modify: `src/log_monitor/cli.py`
- Test: `tests/unit/test_cli.py`

**Step 1: Write test for --format option**

Create or add to `tests/unit/test_cli.py`:

```python
# tests/unit/test_cli.py
"""Tests for CLI module."""

from click.testing import CliRunner
from unittest.mock import patch, MagicMock
import pytest

from log_monitor.cli import cli


class TestAnalyzeFormatOption:
    """Tests for --format option."""

    def test_format_option_accepts_markdown(self):
        """--format markdown is accepted."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create minimal config
            with open("config.yaml", "w") as f:
                f.write("llm:\n  api_key: sk-test\n")
            with open(".env", "w") as f:
                f.write("")

            with patch("log_monitor.cli.DockerLogSource") as mock_source:
                mock_source.return_value.fetch_logs.return_value = []

                result = runner.invoke(cli, ["analyze", "--format", "markdown", "--dry-run"])

            # Should not fail due to format option
            assert "--format" not in result.output or "invalid" not in result.output.lower()

    def test_format_option_accepts_json(self):
        """--format json is accepted."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("config.yaml", "w") as f:
                f.write("llm:\n  api_key: sk-test\n")
            with open(".env", "w") as f:
                f.write("")

            with patch("log_monitor.cli.DockerLogSource") as mock_source:
                mock_source.return_value.fetch_logs.return_value = []

                result = runner.invoke(cli, ["analyze", "--format", "json", "--dry-run"])

            assert "--format" not in result.output or "invalid" not in result.output.lower()

    def test_format_option_rejects_invalid(self):
        """--format with invalid value is rejected."""
        runner = CliRunner()
        result = runner.invoke(cli, ["analyze", "--format", "xml"])

        assert result.exit_code != 0
        assert "invalid" in result.output.lower() or "xml" in result.output.lower()
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_cli.py::TestAnalyzeFormatOption -v`
Expected: FAIL (no --format option)

**Step 3: Add --format option to CLI**

Modify `src/log_monitor/cli.py`:

Add option to analyze command (after existing options):

```python
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["markdown", "json"]),
    default=None,
    help="Output format. Defaults to config setting or 'markdown'.",
)
```

Update analyze function signature:

```python
def analyze(
    start: str | None,
    end: str | None,
    containers: str | None,
    config_path: Path | None,
    env_path: Path | None,
    verbose: bool,
    dry_run: bool,
    episode_limit: int | None,
    output_format: str | None,
) -> None:
```

Update the analyze function to use the format:

After loading config, add:
```python
        # Determine output format (CLI overrides config)
        format_to_use = output_format or config.output.format
```

Update the summarize call:
```python
        summary = summarizer.summarize(chunks, date_str, output_format=format_to_use)
```

Update the output writing:
```python
        # Write output based on format
        if format_to_use == "json":
            from log_monitor.output.json import JsonWriter
            json_writer = JsonWriter(config.output)
            output_path = json_writer.write(
                content=summary,  # Already a dict for JSON
                date=date_str,
                start_time=start_time,
                end_time=end_time,
                containers=containers_analyzed,
                event_count=len(filtered_events),
            )
        else:
            output_path = writer.write(
                content=summary,
                date=date_str,
                start_time=start_time,
                end_time=end_time,
                containers=containers_analyzed,
                event_count=len(filtered_events),
            )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_cli.py::TestAnalyzeFormatOption -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/cli.py tests/unit/test_cli.py
git commit -m "feat: add --format CLI option for output format"
```

---

## Task 7: Enhance Source Linking in Prompts

**Files:**
- Modify: `src/log_monitor/llm/openai.py`
- Test: `tests/unit/test_openai_llm.py`

**Step 1: Write test verifying source linking emphasis in prompts**

Add to `tests/unit/test_openai_llm.py`:

```python
class TestSourceLinkingPrompts:
    """Tests for source linking enforcement in prompts."""

    def test_chunk_prompt_emphasizes_container_field(self):
        """Chunk system prompt requires container field."""
        from log_monitor.llm.openai import CHUNK_SYSTEM_PROMPT

        assert "container" in CHUNK_SYSTEM_PROMPT.lower()
        # Should mention it's required/important
        assert any(word in CHUNK_SYSTEM_PROMPT.lower() for word in ["must", "required", "always"])

    def test_daily_prompt_emphasizes_source_linking(self):
        """Daily prompts emphasize source linking."""
        from log_monitor.llm.openai import DAILY_SYSTEM_PROMPT, DAILY_JSON_SYSTEM_PROMPT

        # Markdown prompt should mention source prefixing
        assert "source" in DAILY_SYSTEM_PROMPT.lower() or "container" in DAILY_SYSTEM_PROMPT.lower()

        # JSON prompt should require container field
        assert "container" in DAILY_JSON_SYSTEM_PROMPT.lower()
```

**Step 2: Run test to verify current state**

Run: `uv run pytest tests/unit/test_openai_llm.py::TestSourceLinkingPrompts -v`
Expected: May FAIL if prompts don't emphasize source linking enough

**Step 3: Update prompts to emphasize source linking**

Modify `src/log_monitor/llm/openai.py`:

Update `CHUNK_SYSTEM_PROMPT`:

```python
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

IMPORTANT: Every incident, warning, and success MUST include the 'container' field with the exact source name from the logs. This is required for traceability.

Respond with valid JSON in this exact format:
{
    "summary": "Brief overview of events",
    "incidents": [{"type": "error|failure|crash", "message": "description", "container": "source_name"}],
    "warnings": [{"type": "warning|degradation", "message": "description", "container": "source_name"}],
    "notable_successes": [{"type": "recovery|success", "message": "description", "container": "source_name"}]
}"""
```

Update `DAILY_SYSTEM_PROMPT`:

```python
DAILY_SYSTEM_PROMPT = """You are a senior SRE creating a daily intelligence report for a homelab.

Based on the chunk summaries provided, create a comprehensive daily report in Markdown format.

Include these sections:
- 🔴 **Top Incidents**: Critical errors requiring attention
- ⚠️ **Warnings & Degradations**: Issues to monitor
- ✅ **Notable Recoveries**: Systems that recovered from issues
- 📈 **Patterns & Trends**: Recurring themes or correlations
- 🧠 **Investigation Suggestions**: What to look into
- 🟢 **Overall System Health**: Brief assessment

IMPORTANT: Always prefix each finding with its source in brackets, e.g., "[nginx] Connection refused". This links issues to their source container/service.

Be concise and actionable. Focus on what needs attention."""
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_openai_llm.py::TestSourceLinkingPrompts -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/llm/openai.py tests/unit/test_openai_llm.py
git commit -m "feat: enhance source linking emphasis in LLM prompts"
```

---

## Task 8: Update Documentation

**Files:**
- Modify: `CLAUDE.md`
- Modify: `config.sample.yaml`

**Step 1: Update CLAUDE.md**

Add to CLAUDE.md after the output section:

```markdown
## Output Formats

The tool supports two output formats:

### Markdown (default)
Human-readable report with emoji section headers.

```bash
log-monitor analyze --format markdown
```

### JSON
Machine-readable structured output for automation.

```bash
log-monitor analyze --format json
```

JSON structure:
```json
{
  "report_date": "2025-11-30",
  "time_window": {"start": "...", "end": "..."},
  "containers_monitored": ["nginx", "postgres"],
  "total_events": 1234,
  "summary": "...",
  "top_incidents": [{"type": "error", "message": "...", "container": "nginx", "severity": "critical"}],
  "warnings": [...],
  "notable_recoveries": [...],
  "patterns": [...],
  "investigation_suggestions": [...]
}
```

Configure default format in `config.yaml`:
```yaml
output:
  format: json  # or "markdown"
```
```

**Step 2: Update config.sample.yaml**

Add format option to config.sample.yaml output section:

```yaml
# Output settings
output:
  directory: ./summaries
  filename_format: "{date}-homelab-summary.md"
  format: markdown  # "markdown" or "json"
```

**Step 3: Commit documentation**

```bash
git add CLAUDE.md config.sample.yaml
git commit -m "docs: document JSON output format and source linking"
```

---

## Summary

**Phase 2 Complete!** Created/Modified:
- `src/log_monitor/output/json.py` - JSON writer
- `src/log_monitor/llm/openai.py` - JSON prompts and output format
- `src/log_monitor/llm/base.py` - Updated interface
- `src/log_monitor/summarizer.py` - Output format support
- `src/log_monitor/cli.py` - --format option
- `src/log_monitor/config.py` - Format config option
- Tests for all components
- Updated documentation

**Total commits:** 8
