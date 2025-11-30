# Log Monitor Feature Expansion Design

**Date:** 2025-11-30
**Status:** Approved

## Overview

This document describes the design for expanding log-monitor with seven new features, organized into four implementation phases.

## Implementation Order

1. **Phase 1: Config Foundation** - Environment variables, sample config
2. **Phase 2: Output Improvements** - JSON output, source linking
3. **Phase 3: Additional Sources** - File sources, Linux system logs
4. **Phase 4: Notifications** - Email notifications

## Phase 1: Config Foundation

### 1.1 Environment Variable Substitution

**Purpose:** Allow `${VARIABLE}` and `${VAR:-default}` syntax in config.yaml.

**Design decisions:**
- Support two syntaxes: `${VAR}` (required) and `${VAR:-default}` (with fallback)
- Run substitution after YAML parsing, before validation
- Environment sources: OS environment, then `.env` file

**Implementation:**
- New file: `src/log_monitor/config_resolver.py`
- Modify: `src/log_monitor/config.py` to call resolver

**Config example:**
```yaml
llm:
  api_key: "${OPENAI_API_KEY}"
  model: "${LLM_MODEL:-gpt-4o-mini}"
```

**Error handling:**
- Missing required variable: `ConfigError: Environment variable 'VAR' not set`
- Log substitutions at DEBUG level (mask sensitive values)

### 1.2 Sample Config File

**Purpose:** Provide a git-tracked template while keeping actual config private.

**Design decisions:**
- Rename `config.yaml` → `config.sample.yaml`
- Add `config.yaml` to `.gitignore`
- Fall back to sample with warning if no local config

**User workflow:**
```bash
cp config.sample.yaml config.yaml
# Edit config.yaml
```

## Phase 2: Output Improvements

### 2.1 Structured JSON Output

**Purpose:** Machine-readable output for automation.

**Design decisions:**
- Mirror markdown structure in JSON
- Add `--format` CLI option (markdown/json)
- Modify daily summary prompt when JSON requested

**Implementation:**
- New file: `src/log_monitor/output/json.py`
- Modify: `cli.py`, `llm/openai.py`

**JSON structure:**
```json
{
  "report_date": "2025-11-30",
  "time_window": {"start": "...", "end": "..."},
  "containers_monitored": ["nginx", "postgres"],
  "total_events": 1234,
  "summary": "...",
  "top_incidents": [
    {"type": "error", "message": "...", "container": "nginx", "severity": "critical"}
  ],
  "warnings": [...],
  "notable_recoveries": [...],
  "patterns": [...],
  "investigation_suggestions": [...]
}
```

### 2.2 Source Linking Enforcement

**Purpose:** Ensure incidents clearly reference their source.

**Design decisions:**
- Enforce via prompt engineering (no structural changes)
- Add validation warning for missing container fields

**Implementation:**
- Modify prompts in `llm/openai.py`
- Add validation in chunk summary parsing

## Phase 3: Additional Sources

### 3.1 File/Folder Log Sources

**Purpose:** Add arbitrary log files as sources.

**Design decisions:**
- Support glob patterns with `**` recursion
- Optional exclude patterns per source
- Each source has a `name` for linking

**Implementation:**
- New file: `src/log_monitor/sources/file.py`
- Modify: `config.py`

**Config structure:**
```yaml
files:
  enabled: true
  sources:
    - name: "nginx-access"
      path: "/var/log/nginx/*.log"
      exclude: ["*access*"]
    - name: "app-logs"
      path: "/var/log/myapp/**/*.log"
```

### 3.2 Linux System Log Sources

**Purpose:** Support journald, auth, cron, and kernel logs.

**Design decisions:**
- Multiple backends with individual enable flags
- Journald filtered by units and priority
- Auto-detect syslog file paths by distro

**Implementation:**
- New file: `src/log_monitor/sources/journald.py`
- New file: `src/log_monitor/sources/syslog.py`
- Modify: `config.py`

**Config structure:**
```yaml
system_logs:
  journald:
    enabled: true
    units: ["nginx", "docker", "ssh"]
    priority: "warning"
  auth:
    enabled: true
  cron:
    enabled: false
  kernel:
    enabled: false
```

**Recommended sources:**
| Source | Purpose | Default |
|--------|---------|---------|
| journald | Aggregated systemd logs | enabled |
| auth | SSH, sudo, authentication | enabled |
| cron | Scheduled job failures | disabled |
| kernel | Hardware/driver issues | disabled |

## Phase 4: Notifications

### 4.1 Email Notifications

**Purpose:** Send HTML email reports via SMTP.

**Design decisions:**
- Generic SMTP with TLS options (not Gmail-specific)
- Convert markdown to HTML with inline CSS
- CLI flag or config-driven auto-send

**Implementation:**
- New file: `src/log_monitor/output/email.py`
- Modify: `cli.py`, `config.py`

**Config structure:**
```yaml
email:
  enabled: false
  smtp:
    host: "${SMTP_HOST:-smtp.gmail.com}"
    port: 587
    tls: "starttls"
    username: "${SMTP_USER}"
    password: "${SMTP_PASSWORD}"
  from: "log-monitor@homelab.local"
  to: ["admin@example.com"]
  subject_format: "Homelab Log Summary - {date}"
```

## New Dependencies

| Feature | Package | Purpose |
|---------|---------|---------|
| System logs | `systemd-python` | Journald access (optional, falls back to subprocess) |
| Email | `markdown` | MD→HTML conversion |

## File Summary

| Phase | New Files | Modified Files |
|-------|-----------|----------------|
| 1 | `config_resolver.py` | `config.py`, `.gitignore` |
| 2 | `output/json.py` | `cli.py`, `llm/openai.py` |
| 3 | `sources/file.py`, `sources/journald.py`, `sources/syslog.py` | `config.py`, `cli.py` |
| 4 | `output/email.py` | `cli.py`, `config.py` |

## Testing Strategy

All features implemented with TDD:
- Unit tests with mocked dependencies
- Integration tests where appropriate
- Fixtures for sample log data
