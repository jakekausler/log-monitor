# Log Monitor MVP - Design Document

**Date:** 2025-11-29
**Status:** Ready for Implementation

## Overview

This document describes the MVP implementation of a homelab log monitoring system that uses LLMs to generate intelligent daily summaries of Docker container logs.

## Design Decisions

### Scope
- **MVP Focus:** Docker logs from single host only
- **Execution Model:** Manual CLI tool (add cron scheduling later)
- **Storage:** In-memory processing, persistent event storage planned for future
- **Output:** Markdown summary files only

### Technology Choices
- **Package Management:** uv (fast, pip-compatible)
- **Configuration:** .env for secrets, config.yaml for settings
- **LLM Provider:** OpenAI with abstraction layer for future providers
- **CLI Framework:** Click
- **Testing:** pytest with unit and integration tests

### Extensibility Points
- Log source abstraction (ready for journald, Loki, etc.)
- LLM client interface (ready for Anthropic, Ollama, etc.)
- Multi-line log reconstruction (handles Docker now, extensible for other formats)

---

## Architecture

### High-Level Flow

```
CLI Invocation
    ↓
Load Configuration (.env + config.yaml)
    ↓
Initialize Docker Log Source
    ↓
Fetch Logs for Time Window
    ↓
Parse & Reconstruct Multi-line Events
    ↓
Group Events into Episodes
    ↓
Chunk Episodes (Token-Safe)
    ↓
LLM: Summarize Each Chunk
    ↓
LLM: Create Daily Summary from Chunk Summaries
    ↓
Write Markdown Report
```

### Project Structure

```
log-monitor/
├── pyproject.toml           # uv/pip project config
├── uv.lock                  # Dependency lock file
├── .env.example             # Template for secrets
├── .env                     # Actual secrets (gitignored)
├── .gitignore
├── config.yaml              # Monitoring configuration
├── README.md                # User-facing documentation
├── .claude/
│   └── CLAUDE.md            # AI assistant context
├── docs/
│   ├── plans/
│   │   ├── initial-plan.md
│   │   └── 2025-11-29-mvp-design.md
│   └── architecture.md      # Technical architecture details
├── src/
│   └── log_monitor/
│       ├── __init__.py
│       ├── __main__.py      # Entry point for python -m log_monitor
│       ├── cli.py           # Click CLI commands
│       ├── config.py        # Config loading and validation
│       ├── models.py        # Data models (LogEvent, Episode, etc.)
│       ├── sources/         # Log source adapters
│       │   ├── __init__.py
│       │   ├── base.py      # Abstract LogSource interface
│       │   └── docker.py    # Docker log implementation
│       ├── processing/      # Core log processing
│       │   ├── __init__.py
│       │   ├── parser.py    # Multi-line reconstruction
│       │   ├── filters.py   # Log filtering logic
│       │   ├── episode.py   # Episode grouping
│       │   └── chunker.py   # Token-safe chunking
│       ├── llm/             # LLM abstraction
│       │   ├── __init__.py
│       │   ├── base.py      # LLMClient interface
│       │   └── openai.py    # OpenAI implementation
│       ├── summarizer.py    # Orchestrates chunk + daily summarization
│       └── output/          # Report generation
│           ├── __init__.py
│           └── markdown.py  # Markdown formatter
├── tests/
│   ├── conftest.py          # Pytest fixtures
│   ├── unit/
│   │   ├── test_parser.py
│   │   ├── test_episode.py
│   │   ├── test_chunker.py
│   │   └── test_filters.py
│   └── integration/
│       ├── test_docker_source.py
│       ├── test_end_to_end.py
│       └── fixtures/
│           └── sample_logs.txt
└── summaries/               # Output directory (gitignored)
```

---

## Component Details

### 1. Configuration System

**Files:** `config.py`, `.env`, `config.yaml`

**`.env` (secrets):**
```bash
OPENAI_API_KEY=sk-...
```

**`config.yaml` (settings):**
```yaml
docker:
  containers:
    include: []      # Empty = all containers
    exclude: []      # Exclude by name/ID

filters:
  min_level: INFO
  exclude_patterns:
    - "health check"
    - "heartbeat"

processing:
  episode:
    time_gap_minutes: 5
    max_events_per_episode: 100
  chunking:
    max_tokens_per_chunk: 6000
    overlap_events: 2

llm:
  provider: openai
  model: gpt-4o-mini
  temperature: 0.3
  max_chunk_summary_tokens: 500
  max_daily_summary_tokens: 2000

output:
  directory: ./summaries
  filename_format: "{date}-homelab-summary.md"
```

**Config Loading:**
- Load .env using python-dotenv
- Parse config.yaml with PyYAML
- Validate required fields
- Return typed config object (dataclass)

---

### 2. Data Models

**File:** `models.py`

```python
@dataclass
class LogEvent:
    timestamp: datetime
    container: str
    level: str  # DEBUG, INFO, WARN, ERROR
    message: str
    raw_lines: list[str]  # Original lines for this event

@dataclass
class Episode:
    events: list[LogEvent]
    start_time: datetime
    end_time: datetime
    container: str

@dataclass
class Chunk:
    episodes: list[Episode]
    estimated_tokens: int

@dataclass
class ChunkSummary:
    summary: str
    incidents: list[dict]
    warnings: list[dict]
    notable_successes: list[dict]
```

---

### 3. Log Sources

**Files:** `sources/base.py`, `sources/docker.py`

**Abstract Interface:**
```python
class LogSource(ABC):
    @abstractmethod
    def fetch_logs(self, start_time: datetime, end_time: datetime) -> list[str]:
        """Fetch raw log lines for time window"""
        pass
```

**Docker Implementation:**
- Use Docker SDK for Python
- Query containers based on include/exclude config
- Fetch logs with `--since` and `--until` timestamps
- Return raw log lines with timestamps

**Multi-line Handling:**
- Docker logs come with timestamps by default
- Merge continuation lines (no timestamp, indented)
- Preserve full stack traces and JSON payloads

---

### 4. Log Processing Pipeline

#### 4.1 Parser (`processing/parser.py`)

**Responsibilities:**
- Detect log entry boundaries (timestamp patterns)
- Reconstruct multi-line events (stack traces, JSON)
- Extract structured fields (timestamp, level, message)
- Return list of LogEvent objects

**Multi-line Detection:**
```python
def is_log_start(line: str) -> bool:
    """Check if line starts a new log entry"""
    # Docker format: 2025-11-29T10:30:45.123456789Z ...
    # Or: [2025-11-29 10:30:45] ...
    # Or: 2025-11-29 10:30:45 ...
```

**Reconstruction Algorithm:**
```
current_event = None
for line in raw_lines:
    if is_log_start(line):
        if current_event:
            yield current_event
        current_event = new_event(line)
    else:
        current_event.append_line(line)
if current_event:
    yield current_event
```

#### 4.2 Filters (`processing/filters.py`)

**Responsibilities:**
- Filter by log level (min_level config)
- Exclude by regex patterns
- Deduplicate high-frequency messages
- Aggregate repeated messages with counts

**Deduplication Strategy:**
```python
def deduplicate(events: list[LogEvent]) -> list[LogEvent]:
    """
    Group identical messages, keep:
    - Message template
    - Occurrence count
    - First/last/sample events
    """
```

#### 4.3 Episode Builder (`processing/episode.py`)

**Responsibilities:**
- Group related events into episodes
- Respect episode boundaries (time gaps, service changes)

**Grouping Strategy:**
```python
def build_episodes(events: list[LogEvent], config) -> list[Episode]:
    """
    Create new episode when:
    - Time gap > configured minutes
    - Container changes
    - Episode reaches max events
    """
```

#### 4.4 Chunker (`processing/chunker.py`)

**Responsibilities:**
- Pack episodes into token-safe chunks
- Never split episodes across chunks
- Add overlap for context continuity

**Algorithm:**
```python
def chunk_episodes(episodes: list[Episode], max_tokens: int) -> list[Chunk]:
    """
    1. Estimate tokens per episode (using tiktoken)
    2. Pack episodes into chunks
    3. Stop before max_tokens limit
    4. Add overlap_events for context
    """
```

**Handling Oversized Episodes:**
- Truncate very long stack traces
- Keep first/last N messages
- Replace verbose INFO with counts

---

### 5. LLM Integration

**Files:** `llm/base.py`, `llm/openai.py`

**Abstract Interface:**
```python
class LLMClient(ABC):
    @abstractmethod
    def summarize_chunk(self, chunk: Chunk) -> ChunkSummary:
        """Generate summary for a single chunk"""
        pass

    @abstractmethod
    def create_daily_summary(self, chunk_summaries: list[ChunkSummary]) -> str:
        """Generate final daily summary from chunk summaries"""
        pass
```

**OpenAI Implementation:**
- Use openai Python SDK
- Structured output with response_format (JSON mode)
- System prompt: "Senior SRE analyzing homelab logs"

**Chunk Summarization Prompt:**
```
You are a senior SRE analyzing homelab logs. Summarize this chunk of log events.

Output JSON with:
- summary: Brief overview (2-3 sentences)
- incidents: List of errors/failures with context
- warnings: List of warnings and degradations
- notable_successes: Recoveries, successful operations

Focus on:
- Root causes, not just symptoms
- Patterns and correlations
- Actionable insights
```

**Daily Summary Prompt:**
```
You are a senior SRE creating a daily intelligence report from chunk summaries.

Create a markdown report with:
- 🔴 Top Incidents
- ⚠️ Warnings & Degradations
- ✅ Notable Recoveries
- 📈 Patterns & Trends
- 🧠 Investigation Suggestions
- 🟢 Overall System Health

Be concise, actionable, and highlight what needs attention.
```

---

### 6. Summarization Orchestrator

**File:** `summarizer.py`

**Responsibilities:**
- Coordinate the full summarization pipeline
- Handle multi-pass LLM calls
- Return final markdown report

**Flow:**
```python
class Summarizer:
    def __init__(self, llm_client: LLMClient, config):
        self.llm = llm_client
        self.config = config

    def summarize(self, chunks: list[Chunk]) -> str:
        """
        1. Summarize each chunk with LLM
        2. Combine chunk summaries with LLM
        3. Return final markdown report
        """
        chunk_summaries = []
        for chunk in chunks:
            summary = self.llm.summarize_chunk(chunk)
            chunk_summaries.append(summary)

        daily_summary = self.llm.create_daily_summary(chunk_summaries)
        return daily_summary
```

---

### 7. Output Generation

**File:** `output/markdown.py`

**Responsibilities:**
- Format daily summary as markdown
- Add metadata (date, time window, containers)
- Write to configured output directory

**Template:**
```markdown
# Homelab Log Summary - {date}

**Time Window:** {start} to {end}
**Containers Monitored:** {container_list}
**Total Events:** {count}

---

{llm_generated_summary}

---

*Generated by log-monitor on {timestamp}*
```

---

### 8. CLI Interface

**File:** `cli.py`

**Commands:**

```bash
# Analyze last 24 hours
log-monitor analyze

# Analyze custom time range
log-monitor analyze --start "2025-11-28 00:00" --end "2025-11-29 00:00"

# Analyze specific containers
log-monitor analyze --containers nginx,postgres

# Test configuration
log-monitor config validate

# Show current configuration
log-monitor config show
```

**Implementation:**
```python
@click.group()
def cli():
    """Homelab log monitoring and LLM-based summarization"""
    pass

@cli.command()
@click.option('--start', help='Start time (ISO or natural)')
@click.option('--end', help='End time (ISO or natural)')
@click.option('--containers', help='Comma-separated container names')
def analyze(start, end, containers):
    """Analyze logs and generate summary"""
    # Load config
    # Initialize components
    # Run pipeline
    # Write output
```

---

## Testing Strategy

### Unit Tests

**`tests/unit/test_parser.py`:**
- Single-line log parsing
- Multi-line stack trace reconstruction
- Timestamp extraction
- Level detection

**`tests/unit/test_episode.py`:**
- Episode boundary detection (time gaps)
- Container-based grouping
- Max events limit

**`tests/unit/test_chunker.py`:**
- Token estimation accuracy
- Episode packing logic
- Overlap handling
- Oversized episode handling

**`tests/unit/test_filters.py`:**
- Log level filtering
- Pattern exclusion
- Deduplication logic

### Integration Tests

**`tests/integration/test_docker_source.py`:**
- Docker SDK integration (with test containers)
- Time window filtering
- Container include/exclude

**`tests/integration/test_end_to_end.py`:**
- Full pipeline with sample logs
- Mock LLM client
- Verify markdown output structure

**Test Fixtures:**
- Sample log files with various formats
- Edge cases (empty logs, only errors, huge stack traces)
- Mock Docker responses

---

## Error Handling

### Graceful Degradation
- Docker connection failure → clear error message
- LLM API failure → retry with exponential backoff
- Token limit exceeded → split chunk further or truncate
- Config errors → validation with helpful messages

### Logging
- Use Python logging module
- Log to stderr (CLI output to stdout)
- Log levels: DEBUG for processing steps, INFO for progress, ERROR for failures

---

## Security Considerations

### Secrets Management
- Never commit .env file
- Provide .env.example template
- Validate OPENAI_API_KEY presence

### Log Content
- Logs may contain sensitive data
- User responsible for what logs they process
- Document in README that summaries inherit log sensitivity

### LLM API
- Use official OpenAI SDK (handles retries, rate limits)
- No logging of API responses (may contain sensitive data)

---

## Future Enhancements

### Planned Expansions
1. **Additional Log Sources**
   - journald
   - Loki
   - Syslog files
   - Home Assistant logs

2. **Persistent Event Storage**
   - SQLite or JSONL for normalized events
   - Re-summarization without re-fetching
   - Historical querying

3. **Additional LLM Providers**
   - Anthropic (Claude)
   - Ollama (local models)
   - Azure OpenAI

4. **Scheduling**
   - Built-in scheduler option
   - Systemd timer example
   - Cron configuration docs

5. **Notifications**
   - Slack/Discord webhooks
   - Email summaries
   - Home Assistant integration

6. **UI/Visualization**
   - Static site generator for summaries
   - Trend graphs
   - Interactive exploration

---

## Success Criteria

### MVP Complete When:
- ✅ Can fetch Docker logs for time window
- ✅ Reconstructs multi-line events correctly
- ✅ Groups events into coherent episodes
- ✅ Chunks episodes without breaking context
- ✅ Generates chunk summaries via OpenAI
- ✅ Produces readable daily summary markdown
- ✅ Configuration via .env + config.yaml works
- ✅ CLI is usable and well-documented
- ✅ Unit and integration tests pass
- ✅ README explains setup and usage

---

## Dependencies

### Core Runtime
- `click` - CLI framework
- `python-dotenv` - Environment variable loading
- `pyyaml` - YAML configuration parsing
- `docker` - Docker SDK for Python
- `openai` - OpenAI API client
- `tiktoken` - Token counting for OpenAI models

### Development
- `pytest` - Testing framework
- `pytest-mock` - Mocking utilities
- `black` - Code formatting
- `ruff` - Fast linting
- `mypy` - Type checking

### Python Version
- Minimum: Python 3.11 (for modern typing features)

---

*This design document is ready for implementation. See IMPLEMENTATION_PLAN.md for detailed build steps.*
