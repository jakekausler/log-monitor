# Log Monitor

A CLI tool for aggregating and summarizing logs from Docker, files, journald, and syslog using LLM.

Log Monitor fetches logs from multiple sources, processes them into meaningful episodes, and uses OpenAI's GPT models to generate intelligent daily summaries highlighting incidents, warnings, and system health.

## Features

- **Multiple Log Sources**: Docker containers, file globs, journald, and syslog (auth, cron, kernel)
- **Multi-line Reconstruction**: Correctly handles stack traces and JSON payloads
- **Smart Filtering**: Filter by log level, exclude noise patterns, and keyword-based importance detection
- **Context-Aware Episode Filtering**: Keeps entire episodes containing important events, preserving surrounding INFO logs for context
- **Episode Deduplication**: Groups duplicate episodes to reduce noise and LLM costs
- **LLM Summarization**: Two-pass summarization (chunk → daily) for comprehensive reports
- **Multiple Output Formats**: Markdown or JSON reports, with optional email delivery
- **Dry Run Mode**: Preview what would be sent to the LLM with cost estimates
- **Episode Export**: Dump episodes as JSONL for external analysis
- **Extensible Architecture**: Abstract interfaces for adding log sources and LLM providers

## Installation

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
# Clone the repository
git clone https://github.com/jakekausler/log-monitor.git
cd log-monitor

# Install dependencies
uv sync
```

## Configuration

### Quick Start

1. **Copy the sample config:**
   ```bash
   cp config.sample.yaml config.yaml
   ```

2. **Create a `.env` file with your API key:**
   ```bash
   echo "OPENAI_API_KEY=your-key-here" > .env
   ```

3. **Customize `config.yaml` as needed**

If you skip step 1, the system will automatically use `config.sample.yaml` with a warning.

### Environment Variables

Required:
- `OPENAI_API_KEY`: Your OpenAI API key (set in `.env` file or environment)

Optional:
- `LLM_MODEL`: Override the LLM model (defaults to `gpt-4o-mini`)

### Configuration File

The config file (`config.yaml`) supports environment variable substitution using `${VAR}` or `${VAR:-default}` syntax:

```yaml
llm:
  api_key: "${OPENAI_API_KEY}"        # From .env or environment
  model: "${LLM_MODEL:-gpt-4o-mini}"  # From .env or use default
```

Full configuration example:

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
  importance_keywords:  # Keywords for logs without recognized levels
    - "error"
    - "failed"
    - "timeout"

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

### Dry Run Mode

Preview what would be sent to the LLM without making API calls:

```bash
uv run log-monitor analyze --dry-run
```

This shows:
- Pipeline statistics (raw logs → parsed → episodes → chunks)
- Episode filtering results (how many episodes contain warnings/errors)
- Token counts and estimated costs
- Preview of the first chunk content

### Testing with Limited Episodes

For testing LLM integration without processing all episodes:

```bash
# Process only 1 episode (useful for testing)
uv run log-monitor analyze --episode-limit 1

# Combine with dry-run to preview
uv run log-monitor analyze --episode-limit 1 --dry-run
```

### Export Episodes (Skip LLM)

Export processed episodes as JSONL for external analysis:

```bash
# Dump to file
uv run log-monitor analyze --dump-episodes episodes.jsonl

# Dump to stdout and pipe to jq
uv run log-monitor analyze --dump-episodes - | jq '.container'
```

### Output Formats

```bash
# Markdown (default)
uv run log-monitor analyze --format markdown

# JSON (machine-readable)
uv run log-monitor analyze --format json

# Send via email (markdown only)
uv run log-monitor analyze --email
```

### Custom Config/Env Files

```bash
# Use custom config file
uv run log-monitor analyze --config /path/to/config.yaml

# Use custom .env file
uv run log-monitor analyze --env /path/to/.env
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
Log Sources (Docker, Files, Journald, Syslog)
    ↓
Parse & Reconstruct Multi-line Events
(handles ANSI colors, multiple timestamp formats)
    ↓
Group into Episodes
(by source + time proximity)
    ↓
Filter Episodes
(keep entire episode if any event is important:
 WARN/ERROR level or matches importance keywords,
 preserving INFO context around errors)
    ↓
Deduplicate Episodes
(group identical episodes, track occurrence count)
    ↓
Chunk for Token Limits
    ↓
LLM: Summarize Each Chunk
    ↓
LLM: Create Daily Summary
    ↓
Output (Markdown/JSON file, Email)
```

### Context-Aware Filtering

Unlike simple log level filtering that drops all INFO logs, Log Monitor uses episode-aware filtering:

1. **All logs are first grouped into episodes** based on container and time proximity
2. **Episodes are kept if they contain any important events**:
   - Events with recognized log levels (WARN, ERROR) that meet the minimum threshold
   - Events without recognized levels that contain importance keywords (e.g., "error", "failed", "timeout")
3. **The entire episode is preserved**, including INFO logs that provide context

This means when you see an error like "Failed to authenticate", you also see the INFO logs before and after it that explain what was happening. The keyword matching also catches important messages from applications that don't use standard log levels.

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
