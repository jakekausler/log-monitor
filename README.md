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
