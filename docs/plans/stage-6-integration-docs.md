# Stage 6: Integration Tests & Documentation

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Complete integration tests and project documentation.

**Success Criteria:** Full pipeline tested end-to-end, README and CLAUDE.md complete.

---

## Task 6.1: Write End-to-End Integration Test

**Files:**
- Create: `tests/integration/test_end_to_end.py`
- Create: `tests/fixtures/sample_logs.txt`

**Step 1: Create sample log fixture**

Write to `tests/fixtures/sample_logs.txt`:

```
2025-11-29T10:00:00.000000000Z INFO Starting application server
2025-11-29T10:00:01.000000000Z DEBUG Loading configuration from /etc/app/config.yaml
2025-11-29T10:00:02.000000000Z INFO Server listening on port 8080
2025-11-29T10:00:05.000000000Z WARN High memory usage detected: 85%
2025-11-29T10:00:10.000000000Z ERROR Connection to database failed
  at connectToDatabase (db.js:42)
  at init (server.js:15)
  at main (index.js:8)
2025-11-29T10:00:11.000000000Z INFO Retrying database connection...
2025-11-29T10:00:12.000000000Z INFO Database connection established
2025-11-29T10:00:15.000000000Z INFO Received health check request
2025-11-29T10:00:20.000000000Z DEBUG Processing request id=abc123
2025-11-29T10:00:21.000000000Z INFO Request completed successfully
2025-11-29T10:00:30.000000000Z ERROR Timeout waiting for upstream response
2025-11-29T10:00:31.000000000Z WARN Falling back to cached data
2025-11-29T10:00:32.000000000Z INFO Response sent with cached data
```

**Step 2: Write integration test**

Write to `tests/integration/test_end_to_end.py`:

```python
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
```

**Step 3: Run integration tests**

```bash
uv run pytest tests/integration/test_end_to_end.py -v
```

Expected: All tests PASS

**Step 4: Commit**

```bash
git add tests/integration/test_end_to_end.py tests/fixtures/sample_logs.txt
git commit -m "test: add end-to-end integration tests"
```

---

## Task 6.2: Create README.md

**Files:**
- Create: `README.md`

**Step 1: Write README**

Write to `README.md`:

```markdown
# Log Monitor

A CLI tool for analyzing homelab Docker logs with LLM-powered summaries.

Log Monitor fetches container logs, processes them into meaningful episodes, and uses OpenAI's GPT models to generate intelligent daily summaries highlighting incidents, warnings, and system health.

## Features

- **Docker Log Collection**: Fetches logs from Docker containers with time-based filtering
- **Multi-line Reconstruction**: Correctly handles stack traces and JSON payloads
- **Smart Filtering**: Filter by log level and exclude noise patterns
- **Episode Grouping**: Groups related log events for coherent analysis
- **LLM Summarization**: Two-pass summarization (chunk → daily) for comprehensive reports
- **Extensible Architecture**: Ready for additional log sources and LLM providers

## Installation

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
# Clone the repository
git clone https://github.com/yourusername/log-monitor.git
cd log-monitor

# Install dependencies
uv sync
```

## Configuration

### Environment Variables

Create a `.env` file with your OpenAI API key:

```bash
cp .env.example .env
# Edit .env with your API key
```

Required:
- `OPENAI_API_KEY`: Your OpenAI API key

### Configuration File

Edit `config.yaml` to customize behavior:

```yaml
# Container filtering
docker:
  containers:
    include: []      # Empty = all containers
    exclude:         # Skip these containers
      - watchtower
      - portainer

# Log filtering
filters:
  min_level: INFO    # DEBUG, INFO, WARN, ERROR
  exclude_patterns:  # Regex patterns to exclude
    - "health.?check"
    - "heartbeat"

# LLM settings
llm:
  model: gpt-4o-mini  # Cost-effective for summaries
  temperature: 0.3

# Output
output:
  directory: ./summaries
```

## Usage

### Basic Usage

Analyze logs from the last 24 hours:

```bash
uv run log-monitor analyze
```

### Custom Time Range

```bash
# Specific dates
uv run log-monitor analyze --start "2025-11-28" --end "2025-11-29"

# With times
uv run log-monitor analyze --start "2025-11-28 00:00" --end "2025-11-28 12:00"

# Yesterday
uv run log-monitor analyze --start yesterday
```

### Specific Containers

```bash
uv run log-monitor analyze --containers nginx,postgres
```

### Verbose Output

```bash
uv run log-monitor analyze -v
```

### Configuration Commands

```bash
# Validate configuration
uv run log-monitor config validate

# Show current configuration
uv run log-monitor config show
```

## Output

Summaries are written to the configured output directory (default: `./summaries/`) as markdown files:

```
summaries/
  2025-11-29-homelab-summary.md
  2025-11-28-homelab-summary.md
```

Each summary includes:
- Time window and containers monitored
- Top incidents requiring attention
- Warnings and degradations
- Notable recoveries
- Patterns and trends
- Investigation suggestions
- Overall system health assessment

## Architecture

```
Raw Docker Logs
    ↓
Parse & Reconstruct Multi-line Events
    ↓
Filter by Level & Patterns
    ↓
Group into Episodes
    ↓
Chunk for Token Limits
    ↓
LLM: Summarize Each Chunk
    ↓
LLM: Create Daily Summary
    ↓
Markdown Report
```

## Development

### Running Tests

```bash
# All tests
uv run pytest

# Unit tests only
uv run pytest tests/unit/

# Integration tests (requires Docker)
uv run pytest tests/integration/

# With coverage
uv run pytest --cov=log_monitor
```

### Linting and Formatting

```bash
# Format code
uv run black src/ tests/

# Lint
uv run ruff check src/ tests/

# Type check
uv run mypy src/
```

## Extending

### Adding New Log Sources

Implement the `LogSource` interface in `src/log_monitor/sources/`:

```python
from log_monitor.sources.base import LogSource

class MyLogSource(LogSource):
    def fetch_logs(self, start_time, end_time):
        # Return list of (source_name, log_line) tuples
        pass

    def list_containers(self):
        # Return list of available sources
        pass
```

### Adding New LLM Providers

Implement the `LLMClient` interface in `src/log_monitor/llm/`:

```python
from log_monitor.llm.base import LLMClient

class MyLLMClient(LLMClient):
    def summarize_chunk(self, chunk):
        # Return ChunkSummary
        pass

    def create_daily_summary(self, chunk_summaries, date):
        # Return markdown string
        pass
```

## License

MIT License - see LICENSE file for details.
```

**Step 2: Commit**

```bash
git add README.md
git commit -m "docs: add comprehensive README"
```

---

## Task 6.3: Create CLAUDE.md

**Files:**
- Create: `.claude/CLAUDE.md`

**Step 1: Write CLAUDE.md**

Write to `.claude/CLAUDE.md`:

```markdown
# Log Monitor - AI Assistant Context

This document provides context for AI assistants working on this codebase.

## Project Overview

Log Monitor is a CLI tool that:
1. Fetches Docker container logs for a time window
2. Parses and reconstructs multi-line events (stack traces, JSON)
3. Filters noise and groups events into episodes
4. Uses OpenAI to generate intelligent summaries
5. Outputs markdown reports

## Architecture

```
src/log_monitor/
├── cli.py           # Click CLI entry point
├── config.py        # Configuration loading (.env + YAML)
├── models.py        # Data models (LogEvent, Episode, Chunk)
├── summarizer.py    # Orchestrates LLM summarization
├── sources/         # Log source adapters
│   ├── base.py      # Abstract LogSource interface
│   └── docker.py    # Docker implementation
├── processing/      # Log processing pipeline
│   ├── parser.py    # Multi-line reconstruction
│   ├── filters.py   # Level and pattern filtering
│   ├── episode.py   # Episode grouping
│   └── chunker.py   # Token-safe chunking
├── llm/             # LLM abstraction
│   ├── base.py      # Abstract LLMClient interface
│   └── openai.py    # OpenAI implementation
└── output/          # Report generation
    └── markdown.py  # Markdown formatting
```

## Key Design Decisions

### Extensibility
- Abstract `LogSource` interface allows adding journald, Loki, etc.
- Abstract `LLMClient` interface allows adding Anthropic, Ollama, etc.
- Configuration-driven behavior for easy customization

### Processing Pipeline
1. **Parser**: Reconstructs multi-line logs using timestamp detection
2. **Filter**: Removes noise before expensive LLM calls
3. **Episode Builder**: Groups related events for coherent summaries
4. **Chunker**: Packs episodes into token-safe chunks, never splitting episodes

### Two-Pass Summarization
1. First pass: Summarize each chunk independently (parallel-friendly)
2. Second pass: Combine chunk summaries into daily report

## Common Tasks

### Adding a New Log Source

1. Create `src/log_monitor/sources/newname.py`
2. Implement `LogSource` interface with `fetch_logs()` and `list_containers()`
3. Add configuration in `config.py`
4. Add tests in `tests/unit/test_newname_source.py`

### Adding a New LLM Provider

1. Create `src/log_monitor/llm/newname.py`
2. Implement `LLMClient` interface
3. Add provider selection in `config.py`
4. Update CLI to use new provider based on config

### Modifying Filters

Filter logic is in `src/log_monitor/processing/filters.py`:
- Log level hierarchy defined in `LEVEL_HIERARCHY`
- Patterns are compiled regex applied to message content

### Changing Output Format

Output logic is in `src/log_monitor/output/markdown.py`:
- `_build_header()`: Metadata at top of report
- `_build_footer()`: Generation info at bottom
- Main content comes from LLM

## Testing

```bash
# Run all tests
uv run pytest

# Run with verbose output
uv run pytest -v

# Run specific test file
uv run pytest tests/unit/test_parser.py

# Run with coverage
uv run pytest --cov=log_monitor --cov-report=html
```

### Test Structure
- `tests/unit/`: Unit tests with mocked dependencies
- `tests/integration/`: Integration tests (may require Docker)
- `tests/fixtures/`: Sample data for tests

## Dependencies

Key dependencies and their purposes:
- `click`: CLI framework
- `python-dotenv`: Load .env files
- `pyyaml`: Parse config.yaml
- `docker`: Docker SDK for fetching logs
- `openai`: OpenAI API client
- `tiktoken`: Token counting for chunking

## Configuration

Two configuration sources:
1. `.env`: Secrets (OPENAI_API_KEY)
2. `config.yaml`: All other settings

Configuration is loaded in `config.py` and validated on startup.

## Error Handling

- Configuration errors fail fast with clear messages
- Docker/API errors are logged but don't crash (continues with other containers)
- LLM errors trigger retries (handled by OpenAI SDK)

## Future Considerations

Planned but not yet implemented:
- Additional log sources (journald, Loki, syslog)
- Additional LLM providers (Anthropic, Ollama)
- Persistent event storage (SQLite/JSONL)
- Notification integrations (Slack, Discord)
- Scheduling daemon mode
```

**Step 2: Commit**

```bash
git add .claude/CLAUDE.md
git commit -m "docs: add CLAUDE.md for AI assistant context"
```

---

## Task 6.4: Run Full Test Suite

**Step 1: Run all tests**

```bash
uv run pytest -v --tb=short
```

Expected: All tests PASS

**Step 2: Run linters**

```bash
uv run black src/ tests/ --check
uv run ruff check src/ tests/
uv run mypy src/
```

Expected: No errors

**Step 3: Commit any fixes**

```bash
git add -A
git commit -m "style: fix any linting issues"
```

---

## Task 6.5: Final Cleanup

**Step 1: Remove temporary test .env if exists**

```bash
rm -f .env  # Only if it was created for testing
```

**Step 2: Verify .gitignore**

Ensure these are ignored:
- `.env`
- `summaries/`
- `__pycache__/`
- `.venv/`

**Step 3: Create initial git tag**

```bash
git tag -a v0.1.0 -m "Initial MVP release"
```

---

## Stage 6 Complete Checklist

- [ ] End-to-end integration tests pass
- [ ] Sample log fixture created
- [ ] README.md complete with usage examples
- [ ] CLAUDE.md provides AI assistant context
- [ ] All tests pass
- [ ] Linters pass
- [ ] Project tagged v0.1.0

---

## MVP Complete!

The log-monitor MVP is now complete. You can:

```bash
# Validate setup
uv run log-monitor config validate

# Analyze logs (requires Docker and .env with OPENAI_API_KEY)
uv run log-monitor analyze

# Run tests
uv run pytest
```

### Next Steps (Post-MVP)

See design document for future enhancements:
1. Additional log sources (journald, Loki)
2. Persistent event storage
3. Additional LLM providers
4. Notification integrations
5. Scheduling options
