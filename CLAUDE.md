# Log Monitor - AI Assistant Context

This document provides context for AI assistants working on this codebase.

## Project Overview

Log Monitor is a CLI tool that:
1. Fetches logs from multiple sources (Docker, files, journald, syslog) for a time window
2. Parses and reconstructs multi-line events (stack traces, JSON)
3. Filters noise and groups events into episodes
4. Uses OpenAI to generate intelligent summaries
5. Outputs markdown or JSON reports

## Architecture

```
src/log_monitor/
├── cli.py           # Click CLI entry point
├── config.py        # Configuration loading (.env + YAML)
├── models.py        # Data models (LogEvent, Episode, Chunk)
├── summarizer.py    # Orchestrates LLM summarization
├── sources/         # Log source adapters
│   ├── base.py      # Abstract LogSource interface
│   ├── docker.py    # Docker container logs
│   ├── file.py      # File/folder logs with glob patterns
│   ├── journald.py  # Systemd journal logs
│   └── syslog.py    # Syslog files (auth, cron, kernel)
├── processing/      # Log processing pipeline
│   ├── parser.py    # Multi-line reconstruction
│   ├── filters.py   # Level and pattern filtering
│   ├── episode.py   # Episode grouping
│   ├── deduplicator.py  # Episode deduplication
│   └── chunker.py   # Token-safe chunking
├── llm/             # LLM abstraction
│   ├── base.py      # Abstract LLMClient interface
│   └── openai.py    # OpenAI implementation
└── output/          # Report generation
    ├── markdown.py  # Markdown formatting
    ├── json.py      # JSON formatting
    └── email.py     # Email notifications with HTML conversion
```

## Key Design Decisions

### Extensibility
- Abstract `LogSource` interface allows adding journald, Loki, etc.
- Abstract `LLMClient` interface allows adding Anthropic, Ollama, etc.
- Configuration-driven behavior for easy customization

### Processing Pipeline
1. **Parser**: Reconstructs multi-line logs using timestamp detection
   - Handles ANSI color codes (strips them)
   - Supports multiple timestamp formats:
     - Docker ISO: `2025-11-29T10:00:00.000000000Z`
     - Space-separated: `2025-11-29 10:00:00.000`
     - Plex: `Nov 30, 2025 09:29:22.949`
     - Apache CLF: `[30/Nov/2025:21:26:44 +0000]`
     - Syslog: `Nov 30 10:00:00`
   - Extracts log levels using 8 pattern strategies:
     - Level at start: `ERROR some message`
     - After timestamp: `2025-11-29 18:57:13 ERROR ...`
     - Bracket timestamp: `[2025-11-29 00:01:53] warning: ...`
     - PostgreSQL: `2025-11-29 12:00:00.000 UTC [123] LOG: ...`
     - RFC3339: `2025-11-29T21:28:46Z WARN [module]`
     - Node-RED style: `30 Nov 12:00:00 - [warn] ...`
     - Module format: `detector.motion WARNING: ...`
     - Fallback: level anywhere in line
2. **Episode Builder**: Groups related events by container and time proximity
3. **Filter**: Episode-aware filtering that keeps entire episodes if they contain important events
   - Preserves INFO context around errors
   - `apply()` for event-level filtering, `apply_to_episodes()` for episode-level
   - `strip_excluded` parameter removes noisy events from kept episodes (default: true)
   - Supports keyword-based importance detection for logs without recognized levels
   - Keywords are also checked in message content even when level is recognized
4. **Deduplicator**: Groups duplicate episodes to reduce LLM API calls
   - Signature based on container + first event message
   - Grouped episodes show occurrence count and time range
   - Configurable minimum occurrences threshold
5. **Chunker**: Packs episodes into token-safe chunks, never splitting episodes

### Two-Pass Summarization
1. First pass: Summarize each chunk independently (parallel-friendly)
2. Second pass: Combine chunk summaries into daily report

## Log Sources

Log Monitor supports multiple log sources that can be enabled simultaneously. All sources implement the `LogSource` interface with `fetch_logs()` and `list_containers()` methods.

### Docker Logs

Fetches logs from Docker containers using the Docker SDK.

**Configuration:**
```yaml
docker:
  containers:
    include: []      # Empty = monitor all containers
    exclude: []      # Container names to skip
```

**Implementation:** `src/log_monitor/sources/docker.py`

### File Logs

Reads logs from files matching glob patterns with optional exclude patterns.

**Features:**
- Supports glob patterns (e.g., `/var/log/nginx/*.log`, `/var/log/**/*.log`)
- Exclude patterns to filter out unwanted files (e.g., `*access*`)
- Multiple timestamp format detection (ISO, Plex, Apache CLF, syslog)
- Time-based filtering
- Skips non-timestamped lines (prevents stack trace bloat)

**Configuration:**
```yaml
files:
  enabled: false
  sources:
    - name: nginx-logs
      path: "/var/log/nginx/*.log"
      exclude:
        - "*access*"
    - name: app-logs
      path: "/var/log/myapp/**/*.log"
```

**Implementation:** `src/log_monitor/sources/file.py`

### Systemd Journal (journald)

Fetches logs from systemd journal using `journalctl` command.

**Features:**
- Filter by systemd units (e.g., nginx, docker, ssh)
- Priority-based filtering (emerg, alert, crit, err, warning, notice, info, debug)
- JSON output parsing
- Automatic timestamp and log level conversion

**Configuration:**
```yaml
system_logs:
  journald:
    enabled: false
    units: ["nginx", "docker", "ssh"]
    priority: warning
```

**Implementation:** `src/log_monitor/sources/journald.py`

**Note:** Requires systemd and `journalctl` command to be available.

### Syslog Files

Reads traditional Linux syslog files (auth, cron, kernel logs).

**Features:**
- Automatic distro detection (tries multiple common paths)
- Syslog timestamp parsing (e.g., "Nov 30 10:00:00")
- Supports auth.log, cron, and kern.log

**Configuration:**
```yaml
system_logs:
  auth:
    enabled: false     # /var/log/auth.log or /var/log/secure
  cron:
    enabled: false     # /var/log/cron
  kernel:
    enabled: false     # /var/log/kern.log
```

**Implementation:** `src/log_monitor/sources/syslog.py`

**File paths tried:**
- auth: `/var/log/auth.log`, `/var/log/secure`
- cron: `/var/log/cron`, `/var/log/cron.log`
- kernel: `/var/log/kern.log`, `/var/log/dmesg`

## Common Tasks

### Adding a New Log Source

1. Create `src/log_monitor/sources/newname.py`
2. Implement `LogSource` interface with `fetch_logs()` and `list_containers()`
3. Add configuration in `config.py`
4. Update `cli.py` to initialize and use the new source
5. Add tests in `tests/unit/test_newname_source.py`

### Adding a New LLM Provider

1. Create `src/log_monitor/llm/newname.py`
2. Implement `LLMClient` interface
3. Add provider selection in `config.py`
4. Update CLI to use new provider based on config

### Modifying Filters

Filter logic is in `src/log_monitor/processing/filters.py`:
- Log level hierarchy defined in `LEVEL_HIERARCHY`
- Exclude patterns are compiled regex applied to message content
- Importance keywords match whole words (case-insensitive) for logs without recognized levels
- `apply_to_episodes()`: Episode-aware filtering (keeps whole episode if any event matches)
- `_is_important()`: Determines if an event triggers episode retention (level-based or keyword-based)

### Deduplication

The `EpisodeDeduplicator` groups duplicate episodes (same container + first error message) to reduce LLM API calls. Located in `src/log_monitor/processing/deduplicator.py`.

**How it works:**
- Generates signature from container name + first event message
- Groups episodes with identical signatures
- Only groups episodes meeting `min_occurrences` threshold
- Keeps one representative episode per group
- Tracks occurrence count and time range (first to last occurrence)

**Configuration in `config.yaml`:**
```yaml
processing:
  deduplication:
    enabled: true       # Enable/disable deduplication
    min_occurrences: 2  # Minimum occurrences to group (episodes below this stay separate)
```

**Output format:**
- Single occurrences: `--- Episode (container) ---`
- Grouped duplicates: `--- Episode (container) [Occurred 5 times: 10:00:00 - 14:30:00] ---`

**Benefits:**
- Reduces number of chunks sent to LLM
- Lower API costs
- Clearer summaries (grouped duplicates instead of repeated noise)
- Preserves important patterns while reducing redundancy

### Changing Output Format

The tool supports two output formats:

#### Markdown (default)
Human-readable report with emoji section headers. Output logic in `src/log_monitor/output/markdown.py`:
- `_build_header()`: Metadata at top of report
- `_build_footer()`: Generation info at bottom
- Main content comes from LLM

#### JSON
Machine-readable structured output for automation. Output logic in `src/log_monitor/output/json.py`:
- Structured format with metadata and LLM-generated sections
- Includes report_date, time_window, containers_monitored, total_events
- LLM sections: summary, top_incidents, warnings, notable_recoveries, patterns, investigation_suggestions

**CLI Usage:**
```bash
# Use markdown format (default)
log-monitor analyze --format markdown

# Use JSON format
log-monitor analyze --format json
```

**Configuration:**
Set default format in `config.yaml`:
```yaml
output:
  format: json  # or "markdown"
```

CLI `--format` option overrides config file setting.

### Email Notifications

Send reports via email after generation. Only supports markdown format.

**CLI Usage:**
```bash
# Send report via email
log-monitor analyze --email

# Works with other options
log-monitor analyze --email --start yesterday --containers nginx
```

**Configuration in `config.yaml`:**
```yaml
email:
  enabled: true
  smtp:
    host: smtp.gmail.com
    port: 587
    tls: starttls    # starttls, ssl, or none
    username: "${SMTP_USER}"
    password: "${SMTP_PASSWORD}"
  from: "homelab@example.com"
  to:
    - "admin@example.com"
  subject_format: "Homelab Log Summary - {date}"
```

**TLS Modes:**
- `starttls` - Start unencrypted, upgrade to TLS (port 587, default for Gmail)
- `ssl` - Implicit TLS from start (port 465)
- `none` - No encryption (local SMTP servers only)

**Gmail Setup:**
1. Enable 2-factor authentication on your Google account
2. Generate an App Password at https://myaccount.google.com/apppasswords
3. Use the App Password as `${SMTP_PASSWORD}` in your `.env` file

**Implementation:**
- Located in `src/log_monitor/output/email.py`
- Converts markdown to HTML using the `markdown` library
- Sends multipart email with both plain text and HTML versions
- Styled HTML with responsive CSS for good email client compatibility

**Notes:**
- Email only works with markdown format (warns if used with JSON)
- Warns if `--email` used but email not configured
- Email is sent after file output completes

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
- `markdown`: Markdown to HTML conversion for email notifications

## Configuration

Configuration is loaded from multiple sources and supports environment variable substitution.

### Configuration Files

- `config.sample.yaml` - Template config (checked into git)
- `config.yaml` - Your local config (gitignored)
- `.env` - Secrets and environment variables (gitignored)

To get started:
```bash
cp config.sample.yaml config.yaml
# Edit config.yaml with your settings
```

If `config.yaml` doesn't exist, the system will automatically fall back to `config.sample.yaml` with a warning.

### Environment Variables in Config

The config system supports environment variable substitution using shell-like syntax:

- `${VAR}` - Required variable, errors if not set
- `${VAR:-default}` - Optional variable with default value

**Example:**
```yaml
llm:
  api_key: "${OPENAI_API_KEY}"
  model: "${LLM_MODEL:-gpt-4o-mini}"
```

Variables are resolved from:
1. OS environment variables
2. `.env` file (takes precedence)

This allows you to:
- Store secrets in `.env` file instead of config
- Use different values in different environments
- Share a common config with team-specific secrets

Configuration is loaded in `config.py` and validated on startup.

## CLI Options

The `analyze` command supports these options:

| Option | Description |
|--------|-------------|
| `--start` | Start time (ISO, "yesterday", or natural language) |
| `--end` | End time (defaults to now) |
| `--containers` | Comma-separated container names to include |
| `--config` | Path to config file (default: `config.yaml`) |
| `--env` | Path to .env file (default: `.env`) |
| `-v, --verbose` | Enable verbose logging |
| `--dry-run` | Preview without LLM calls, show cost estimate |
| `--episode-limit` | Limit episodes processed (for testing) |
| `--format` | Output format: `markdown` or `json` |
| `--email` | Send report via email after generation |
| `--dump-episodes` | Dump episodes as JSONL (skips LLM). Use `-` for stdout |

### Dump Episodes Mode

The `--dump-episodes` option outputs all processed episodes as JSONL without making LLM calls. Useful for debugging, external analysis, or piping to other tools:

```bash
# Dump to file
uv run log-monitor analyze --dump-episodes episodes.jsonl

# Dump to stdout
uv run log-monitor analyze --dump-episodes - | jq '.container'
```

Each line is a JSON object with:
- `container`: Source container/service name
- `occurrence_count`: Number of times this episode occurred (if deduplicated)
- `first_occurrence`, `last_occurrence`: Timestamps
- `event_count`: Number of events in episode
- `events`: Array of `{timestamp, level, message}`

## Error Handling

- Configuration errors fail fast with clear messages
- Docker/API errors are logged but don't crash (continues with other containers)
- LLM errors trigger retries (handled by OpenAI SDK)

## Future Considerations

Planned but not yet implemented:
- Additional log sources (Loki, remote syslog, AWS CloudWatch)
- Additional LLM providers (Anthropic, Ollama)
- Persistent event storage (SQLite/JSONL)
- Additional notification integrations (Slack, Discord)
- Scheduling daemon mode
