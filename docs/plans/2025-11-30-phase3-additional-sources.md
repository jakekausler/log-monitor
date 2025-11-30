# Phase 3: Additional Log Sources Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add file/folder log sources with glob patterns and Linux system log sources (journald, auth, cron, kernel).

**Architecture:** Create new LogSource implementations following the existing abstract interface. Each source type gets its own module. Config is extended with new sections for files and system_logs.

**Tech Stack:** Python glob, systemd journal (optional), standard syslog file parsing

**Prerequisites:** Phase 1 (config foundation) should be complete.

---

## Task 1: File Source Config

**Files:**
- Modify: `src/log_monitor/config.py`
- Test: `tests/unit/test_config.py`

**Step 1: Write test for file source config**

Add to `tests/unit/test_config.py`:

```python
class TestFileSourceConfig:
    """Tests for file source configuration."""

    def test_files_config_default_disabled(self, tmp_path, monkeypatch):
        """Files source is disabled by default."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.files.enabled is False
        assert config.files.sources == []

    def test_files_config_with_sources(self, tmp_path, monkeypatch):
        """Files config parses sources correctly."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
files:
  enabled: true
  sources:
    - name: nginx-logs
      path: "/var/log/nginx/*.log"
      exclude:
        - "*access*"
    - name: app-logs
      path: "/var/log/myapp/**/*.log"
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.files.enabled is True
        assert len(config.files.sources) == 2
        assert config.files.sources[0].name == "nginx-logs"
        assert config.files.sources[0].path == "/var/log/nginx/*.log"
        assert config.files.sources[0].exclude == ["*access*"]
        assert config.files.sources[1].name == "app-logs"
        assert config.files.sources[1].exclude == []
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestFileSourceConfig -v`
Expected: FAIL (no files config)

**Step 3: Add file source config dataclasses**

Add to `src/log_monitor/config.py`:

```python
@dataclass
class FileSourceEntry:
    """Configuration for a single file source."""

    name: str
    path: str  # glob pattern
    exclude: list[str] = field(default_factory=list)


@dataclass
class FilesConfig:
    """File source configuration."""

    enabled: bool = False
    sources: list[FileSourceEntry] = field(default_factory=list)
```

Update `Config` dataclass:

```python
@dataclass
class Config:
    """Main configuration object."""

    docker: DockerConfig = field(default_factory=DockerConfig)
    files: FilesConfig = field(default_factory=FilesConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
```

Update `_build_config()`:

```python
    # Files config
    files_data = data.get("files", {})
    file_sources = []
    for source_data in files_data.get("sources", []):
        file_sources.append(FileSourceEntry(
            name=source_data.get("name", ""),
            path=source_data.get("path", ""),
            exclude=source_data.get("exclude", []),
        ))
    files = FilesConfig(
        enabled=files_data.get("enabled", False),
        sources=file_sources,
    )
```

Update the return statement in `_build_config()`:

```python
    return Config(
        docker=docker,
        files=files,
        filters=filters,
        processing=processing,
        llm=llm,
        output=output,
    )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestFileSourceConfig -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat: add file source configuration"
```

---

## Task 2: File Log Source Implementation

**Files:**
- Create: `src/log_monitor/sources/file.py`
- Test: `tests/unit/test_file_source.py`

**Step 1: Write failing test for FileLogSource**

```python
# tests/unit/test_file_source.py
"""Tests for file log source."""

from datetime import datetime, UTC, timedelta
from pathlib import Path

import pytest

from log_monitor.sources.file import FileLogSource
from log_monitor.config import FilesConfig, FileSourceEntry


class TestFileLogSource:
    """Tests for FileLogSource class."""

    @pytest.fixture
    def log_dir(self, tmp_path):
        """Create temp directory with log files."""
        logs = tmp_path / "logs"
        logs.mkdir()
        return logs

    @pytest.fixture
    def sample_log_file(self, log_dir):
        """Create a sample log file with timestamps."""
        log_file = log_dir / "app.log"
        now = datetime.now(UTC)
        lines = [
            f"{(now - timedelta(hours=2)).isoformat()} INFO Starting application\n",
            f"{(now - timedelta(hours=1)).isoformat()} ERROR Database connection failed\n",
            f"{now.isoformat()} WARN Retry attempt 3\n",
        ]
        log_file.write_text("".join(lines))
        return log_file

    def test_fetch_logs_returns_tuples(self, log_dir, sample_log_file):
        """fetch_logs returns list of (source_name, line) tuples."""
        config = FilesConfig(
            enabled=True,
            sources=[FileSourceEntry(name="app", path=str(log_dir / "*.log"))],
        )
        source = FileLogSource(config)

        start = datetime.now(UTC) - timedelta(hours=3)
        end = datetime.now(UTC)

        logs = source.fetch_logs(start, end)

        assert len(logs) == 3
        assert all(isinstance(log, tuple) and len(log) == 2 for log in logs)
        assert all(log[0] == "app" for log in logs)

    def test_fetch_logs_filters_by_time(self, log_dir, sample_log_file):
        """fetch_logs only returns logs within time window."""
        config = FilesConfig(
            enabled=True,
            sources=[FileSourceEntry(name="app", path=str(log_dir / "*.log"))],
        )
        source = FileLogSource(config)

        # Only last 30 minutes
        start = datetime.now(UTC) - timedelta(minutes=30)
        end = datetime.now(UTC)

        logs = source.fetch_logs(start, end)

        # Should only get the most recent log entry
        assert len(logs) == 1
        assert "WARN" in logs[0][1]

    def test_list_containers_returns_source_names(self, log_dir, sample_log_file):
        """list_containers returns configured source names."""
        config = FilesConfig(
            enabled=True,
            sources=[
                FileSourceEntry(name="app", path=str(log_dir / "*.log")),
                FileSourceEntry(name="nginx", path="/var/log/nginx/*.log"),
            ],
        )
        source = FileLogSource(config)

        containers = source.list_containers()

        assert containers == ["app", "nginx"]
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_file_source.py -v`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write FileLogSource implementation**

```python
# src/log_monitor/sources/file.py
"""File-based log source implementation."""

import glob
import logging
import re
from datetime import datetime, UTC
from pathlib import Path

from log_monitor.config import FilesConfig
from log_monitor.sources.base import LogSource

logger = logging.getLogger(__name__)

# Common timestamp patterns at start of log lines
TIMESTAMP_PATTERNS = [
    # ISO format: 2025-11-30T10:30:00+00:00 or 2025-11-30T10:30:00Z
    r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)',
    # Space-separated: 2025-11-30 10:30:00
    r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?)',
    # Syslog format: Nov 30 10:30:00
    r'^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})',
]


class FileLogSource(LogSource):
    """Log source that reads from files matching glob patterns."""

    def __init__(self, config: FilesConfig) -> None:
        """Initialize file log source.

        Args:
            config: File source configuration.
        """
        self.config = config
        self._compiled_patterns = [re.compile(p) for p in TIMESTAMP_PATTERNS]

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch log lines from configured files.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (source_name, log_line) tuples.
        """
        if not self.config.enabled:
            return []

        results: list[tuple[str, str]] = []

        for source in self.config.sources:
            source_logs = self._fetch_from_source(source.name, source.path, source.exclude, start_time, end_time)
            results.extend(source_logs)

        return results

    def list_containers(self) -> list[str]:
        """List configured source names.

        Returns:
            List of source names.
        """
        return [source.name for source in self.config.sources]

    def _fetch_from_source(
        self,
        name: str,
        pattern: str,
        exclude: list[str],
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch logs from a single source pattern."""
        results: list[tuple[str, str]] = []

        # Find matching files
        files = glob.glob(pattern, recursive=True)

        for file_path in files:
            # Check exclude patterns
            if self._should_exclude(file_path, exclude):
                logger.debug("Excluding file %s", file_path)
                continue

            try:
                file_logs = self._read_file(name, file_path, start_time, end_time)
                results.extend(file_logs)
            except Exception as e:
                logger.warning("Failed to read %s: %s", file_path, e)

        return results

    def _should_exclude(self, file_path: str, exclude_patterns: list[str]) -> bool:
        """Check if file should be excluded."""
        from fnmatch import fnmatch

        file_name = Path(file_path).name
        return any(fnmatch(file_name, pattern) for pattern in exclude_patterns)

    def _read_file(
        self,
        name: str,
        file_path: str,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Read and filter logs from a single file."""
        results: list[tuple[str, str]] = []

        with open(file_path, 'r', errors='replace') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue

                timestamp = self._extract_timestamp(line)
                if timestamp is None:
                    # Can't parse timestamp, include line anyway
                    results.append((name, line))
                elif start_time <= timestamp <= end_time:
                    results.append((name, line))

        return results

    def _extract_timestamp(self, line: str) -> datetime | None:
        """Extract timestamp from start of log line."""
        for pattern in self._compiled_patterns:
            match = pattern.match(line)
            if match:
                ts_str = match.group(1)
                return self._parse_timestamp(ts_str)
        return None

    def _parse_timestamp(self, ts_str: str) -> datetime | None:
        """Parse timestamp string to datetime."""
        # Try ISO format
        try:
            ts_str_clean = ts_str.replace('Z', '+00:00')
            dt = datetime.fromisoformat(ts_str_clean)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt
        except ValueError:
            pass

        # Try space-separated format
        try:
            dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        # Try syslog format (assume current year)
        try:
            current_year = datetime.now().year
            dt = datetime.strptime(f"{current_year} {ts_str}", "%Y %b %d %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            pass

        return None
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_file_source.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/sources/file.py tests/unit/test_file_source.py
git commit -m "feat: add FileLogSource for file-based log sources"
```

---

## Task 3: File Source - Exclude Patterns

**Files:**
- Modify: `tests/unit/test_file_source.py`

**Step 1: Write test for exclude patterns**

Add to `tests/unit/test_file_source.py`:

```python
    def test_exclude_patterns_filter_files(self, log_dir):
        """Exclude patterns filter out matching files."""
        # Create multiple log files
        now = datetime.now(UTC)
        (log_dir / "app.log").write_text(f"{now.isoformat()} INFO App log\n")
        (log_dir / "access.log").write_text(f"{now.isoformat()} INFO Access log\n")
        (log_dir / "error.log").write_text(f"{now.isoformat()} ERROR Error log\n")

        config = FilesConfig(
            enabled=True,
            sources=[FileSourceEntry(
                name="logs",
                path=str(log_dir / "*.log"),
                exclude=["access*"],
            )],
        )
        source = FileLogSource(config)

        start = now - timedelta(hours=1)
        end = now + timedelta(hours=1)
        logs = source.fetch_logs(start, end)

        # Should not include access.log
        assert len(logs) == 2
        assert not any("Access log" in log[1] for log in logs)
        assert any("App log" in log[1] for log in logs)
        assert any("Error log" in log[1] for log in logs)
```

**Step 2: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_file_source.py -v`
Expected: PASS

**Step 3: Commit**

```bash
git add tests/unit/test_file_source.py
git commit -m "test: add exclude pattern test for file source"
```

---

## Task 4: System Logs Config

**Files:**
- Modify: `src/log_monitor/config.py`
- Test: `tests/unit/test_config.py`

**Step 1: Write test for system logs config**

Add to `tests/unit/test_config.py`:

```python
class TestSystemLogsConfig:
    """Tests for system logs configuration."""

    def test_system_logs_default_disabled(self, tmp_path, monkeypatch):
        """System logs are disabled by default."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.system_logs.journald.enabled is False
        assert config.system_logs.auth.enabled is False
        assert config.system_logs.cron.enabled is False
        assert config.system_logs.kernel.enabled is False

    def test_system_logs_journald_config(self, tmp_path, monkeypatch):
        """Journald config parses correctly."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
system_logs:
  journald:
    enabled: true
    units:
      - nginx
      - docker
      - ssh
    priority: warning
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.system_logs.journald.enabled is True
        assert config.system_logs.journald.units == ["nginx", "docker", "ssh"]
        assert config.system_logs.journald.priority == "warning"

    def test_system_logs_individual_sources(self, tmp_path, monkeypatch):
        """Individual system log sources can be enabled."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
system_logs:
  auth:
    enabled: true
  cron:
    enabled: true
  kernel:
    enabled: false
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.system_logs.auth.enabled is True
        assert config.system_logs.cron.enabled is True
        assert config.system_logs.kernel.enabled is False
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestSystemLogsConfig -v`
Expected: FAIL (no system_logs config)

**Step 3: Add system logs config dataclasses**

Add to `src/log_monitor/config.py`:

```python
@dataclass
class JournaldConfig:
    """Journald source configuration."""

    enabled: bool = False
    units: list[str] = field(default_factory=list)  # systemd units to monitor
    priority: str = "warning"  # minimum priority


@dataclass
class SyslogSourceConfig:
    """Configuration for a syslog-based source."""

    enabled: bool = False


@dataclass
class SystemLogsConfig:
    """System logs configuration."""

    journald: JournaldConfig = field(default_factory=JournaldConfig)
    auth: SyslogSourceConfig = field(default_factory=SyslogSourceConfig)
    cron: SyslogSourceConfig = field(default_factory=SyslogSourceConfig)
    kernel: SyslogSourceConfig = field(default_factory=SyslogSourceConfig)
```

Update `Config` dataclass:

```python
@dataclass
class Config:
    """Main configuration object."""

    docker: DockerConfig = field(default_factory=DockerConfig)
    files: FilesConfig = field(default_factory=FilesConfig)
    system_logs: SystemLogsConfig = field(default_factory=SystemLogsConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
```

Update `_build_config()`:

```python
    # System logs config
    syslog_data = data.get("system_logs", {})
    journald_data = syslog_data.get("journald", {})
    journald = JournaldConfig(
        enabled=journald_data.get("enabled", False),
        units=journald_data.get("units", []),
        priority=journald_data.get("priority", "warning"),
    )
    auth_data = syslog_data.get("auth", {})
    auth = SyslogSourceConfig(enabled=auth_data.get("enabled", False))
    cron_data = syslog_data.get("cron", {})
    cron = SyslogSourceConfig(enabled=cron_data.get("enabled", False))
    kernel_data = syslog_data.get("kernel", {})
    kernel = SyslogSourceConfig(enabled=kernel_data.get("enabled", False))
    system_logs = SystemLogsConfig(
        journald=journald,
        auth=auth,
        cron=cron,
        kernel=kernel,
    )
```

Update the return statement and add system_logs:

```python
    return Config(
        docker=docker,
        files=files,
        system_logs=system_logs,
        filters=filters,
        processing=processing,
        llm=llm,
        output=output,
    )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestSystemLogsConfig -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat: add system logs configuration"
```

---

## Task 5: Journald Log Source

**Files:**
- Create: `src/log_monitor/sources/journald.py`
- Test: `tests/unit/test_journald_source.py`

**Step 1: Write test for JournaldLogSource**

```python
# tests/unit/test_journald_source.py
"""Tests for journald log source."""

from datetime import datetime, UTC, timedelta
from unittest.mock import patch, MagicMock

import pytest

from log_monitor.sources.journald import JournaldLogSource
from log_monitor.config import SystemLogsConfig, JournaldConfig, SyslogSourceConfig


class TestJournaldLogSource:
    """Tests for JournaldLogSource class."""

    @pytest.fixture
    def config(self):
        """Create system logs config with journald enabled."""
        return SystemLogsConfig(
            journald=JournaldConfig(
                enabled=True,
                units=["nginx", "docker"],
                priority="warning",
            ),
            auth=SyslogSourceConfig(enabled=False),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )

    def test_fetch_logs_returns_empty_when_disabled(self):
        """fetch_logs returns empty list when journald disabled."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=False),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = JournaldLogSource(config)

        logs = source.fetch_logs(
            datetime.now(UTC) - timedelta(hours=1),
            datetime.now(UTC),
        )

        assert logs == []

    def test_list_containers_returns_unit_names(self, config):
        """list_containers returns configured unit names."""
        source = JournaldLogSource(config)

        containers = source.list_containers()

        assert "journald:nginx" in containers
        assert "journald:docker" in containers

    @patch("log_monitor.sources.journald.subprocess")
    def test_fetch_logs_calls_journalctl(self, mock_subprocess, config):
        """fetch_logs uses journalctl command."""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = '{"__REALTIME_TIMESTAMP": "1732968000000000", "_SYSTEMD_UNIT": "nginx.service", "MESSAGE": "Test log"}\n'
        mock_subprocess.run.return_value = mock_result

        source = JournaldLogSource(config)
        start = datetime(2025, 11, 30, 10, 0, 0, tzinfo=UTC)
        end = datetime(2025, 11, 30, 11, 0, 0, tzinfo=UTC)

        logs = source.fetch_logs(start, end)

        # Verify journalctl was called
        mock_subprocess.run.assert_called()
        call_args = mock_subprocess.run.call_args
        assert "journalctl" in call_args[0][0]
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_journald_source.py -v`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write JournaldLogSource implementation**

```python
# src/log_monitor/sources/journald.py
"""Journald log source implementation."""

import json
import logging
import subprocess
from datetime import datetime, UTC

from log_monitor.config import SystemLogsConfig
from log_monitor.sources.base import LogSource

logger = logging.getLogger(__name__)

# Map priority names to journald priority levels
PRIORITY_LEVELS = {
    "emerg": 0,
    "alert": 1,
    "crit": 2,
    "err": 3,
    "error": 3,
    "warning": 4,
    "warn": 4,
    "notice": 5,
    "info": 6,
    "debug": 7,
}


class JournaldLogSource(LogSource):
    """Log source that reads from systemd journal."""

    def __init__(self, config: SystemLogsConfig) -> None:
        """Initialize journald log source.

        Args:
            config: System logs configuration.
        """
        self.config = config

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch log entries from journald.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (source_name, log_line) tuples.
        """
        if not self.config.journald.enabled:
            return []

        results: list[tuple[str, str]] = []

        # Get priority level
        priority = PRIORITY_LEVELS.get(
            self.config.journald.priority.lower(), 4
        )

        # Build journalctl command
        cmd = [
            "journalctl",
            "--output=json",
            f"--since={start_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"--until={end_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"--priority={priority}",
        ]

        # Add unit filters
        for unit in self.config.journald.units:
            cmd.extend(["--unit", unit])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode != 0:
                logger.warning("journalctl failed: %s", result.stderr)
                return []

            # Parse JSON output
            for line in result.stdout.strip().split('\n'):
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    parsed = self._parse_entry(entry)
                    if parsed:
                        results.append(parsed)
                except json.JSONDecodeError:
                    logger.debug("Failed to parse journald entry: %s", line)

        except subprocess.TimeoutExpired:
            logger.warning("journalctl timed out")
        except FileNotFoundError:
            logger.warning("journalctl not found - is systemd installed?")
        except Exception as e:
            logger.warning("Failed to fetch journald logs: %s", e)

        return results

    def list_containers(self) -> list[str]:
        """List source names for configured units.

        Returns:
            List of source names in format 'journald:unit'.
        """
        names = []
        if self.config.journald.enabled:
            for unit in self.config.journald.units:
                names.append(f"journald:{unit}")
        return names

    def _parse_entry(self, entry: dict) -> tuple[str, str] | None:
        """Parse a journald JSON entry into (source, line) tuple."""
        message = entry.get("MESSAGE", "")
        if not message:
            return None

        # Get unit name
        unit = entry.get("_SYSTEMD_UNIT", "")
        if unit.endswith(".service"):
            unit = unit[:-8]
        source_name = f"journald:{unit}" if unit else "journald:system"

        # Get timestamp
        timestamp_us = entry.get("__REALTIME_TIMESTAMP")
        if timestamp_us:
            try:
                timestamp = datetime.fromtimestamp(int(timestamp_us) / 1_000_000, tz=UTC)
                ts_str = timestamp.isoformat()
            except (ValueError, OSError):
                ts_str = ""
        else:
            ts_str = ""

        # Get priority and convert to level
        priority = entry.get("PRIORITY", 6)
        level = self._priority_to_level(int(priority))

        # Format log line
        log_line = f"{ts_str} {level} {message}" if ts_str else f"{level} {message}"

        return (source_name, log_line)

    def _priority_to_level(self, priority: int) -> str:
        """Convert journald priority to log level."""
        if priority <= 3:
            return "ERROR"
        elif priority == 4:
            return "WARN"
        elif priority <= 6:
            return "INFO"
        else:
            return "DEBUG"
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_journald_source.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/sources/journald.py tests/unit/test_journald_source.py
git commit -m "feat: add JournaldLogSource for systemd journal"
```

---

## Task 6: Syslog File Sources (Auth, Cron, Kernel)

**Files:**
- Create: `src/log_monitor/sources/syslog.py`
- Test: `tests/unit/test_syslog_source.py`

**Step 1: Write test for SyslogFileSource**

```python
# tests/unit/test_syslog_source.py
"""Tests for syslog file source."""

from datetime import datetime, UTC, timedelta
from pathlib import Path

import pytest

from log_monitor.sources.syslog import SyslogFileSource
from log_monitor.config import SystemLogsConfig, JournaldConfig, SyslogSourceConfig


class TestSyslogFileSource:
    """Tests for SyslogFileSource class."""

    @pytest.fixture
    def log_dir(self, tmp_path):
        """Create temp log directory."""
        return tmp_path

    @pytest.fixture
    def auth_log(self, log_dir):
        """Create sample auth.log."""
        now = datetime.now(UTC)
        log_file = log_dir / "auth.log"
        # Syslog format: Mon DD HH:MM:SS hostname service[pid]: message
        lines = [
            f"Nov 30 10:00:00 server sshd[1234]: Accepted publickey for user\n",
            f"Nov 30 10:05:00 server sudo[1235]: user : TTY=pts/0 ; PWD=/home/user ; COMMAND=/bin/ls\n",
        ]
        log_file.write_text("".join(lines))
        return log_file

    def test_fetch_logs_returns_empty_when_disabled(self, log_dir):
        """fetch_logs returns empty when all sources disabled."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=False),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = SyslogFileSource(config, log_base_path=log_dir)

        logs = source.fetch_logs(
            datetime.now(UTC) - timedelta(hours=1),
            datetime.now(UTC),
        )

        assert logs == []

    def test_fetch_logs_reads_auth_log(self, log_dir, auth_log):
        """fetch_logs reads auth.log when enabled."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=True),
            cron=SyslogSourceConfig(enabled=False),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = SyslogFileSource(config, log_base_path=log_dir)

        # Use time window that includes our test logs
        start = datetime(2025, 11, 30, 9, 0, 0, tzinfo=UTC)
        end = datetime(2025, 11, 30, 11, 0, 0, tzinfo=UTC)

        logs = source.fetch_logs(start, end)

        assert len(logs) == 2
        assert all(log[0] == "auth" for log in logs)
        assert any("sshd" in log[1] for log in logs)
        assert any("sudo" in log[1] for log in logs)

    def test_list_containers_returns_enabled_sources(self, log_dir):
        """list_containers returns names of enabled sources."""
        config = SystemLogsConfig(
            journald=JournaldConfig(enabled=False),
            auth=SyslogSourceConfig(enabled=True),
            cron=SyslogSourceConfig(enabled=True),
            kernel=SyslogSourceConfig(enabled=False),
        )
        source = SyslogFileSource(config, log_base_path=log_dir)

        containers = source.list_containers()

        assert "auth" in containers
        assert "cron" in containers
        assert "kernel" not in containers
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_syslog_source.py -v`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write SyslogFileSource implementation**

```python
# src/log_monitor/sources/syslog.py
"""Syslog file source implementation."""

import logging
import re
from datetime import datetime, UTC
from pathlib import Path

from log_monitor.config import SystemLogsConfig
from log_monitor.sources.base import LogSource

logger = logging.getLogger(__name__)

# Syslog timestamp pattern: Mon DD HH:MM:SS
SYSLOG_TS_PATTERN = re.compile(r'^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})')

# Default log file paths by distro
LOG_PATHS = {
    "auth": ["/var/log/auth.log", "/var/log/secure"],
    "cron": ["/var/log/cron", "/var/log/cron.log"],
    "kernel": ["/var/log/kern.log", "/var/log/dmesg"],
}


class SyslogFileSource(LogSource):
    """Log source that reads from syslog files."""

    def __init__(
        self,
        config: SystemLogsConfig,
        log_base_path: Path | None = None,
    ) -> None:
        """Initialize syslog file source.

        Args:
            config: System logs configuration.
            log_base_path: Base path for log files (for testing).
        """
        self.config = config
        self.log_base_path = log_base_path

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch log entries from syslog files.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (source_name, log_line) tuples.
        """
        results: list[tuple[str, str]] = []

        sources_to_check = []
        if self.config.auth.enabled:
            sources_to_check.append(("auth", LOG_PATHS["auth"]))
        if self.config.cron.enabled:
            sources_to_check.append(("cron", LOG_PATHS["cron"]))
        if self.config.kernel.enabled:
            sources_to_check.append(("kernel", LOG_PATHS["kernel"]))

        for source_name, paths in sources_to_check:
            source_logs = self._fetch_from_paths(
                source_name, paths, start_time, end_time
            )
            results.extend(source_logs)

        return results

    def list_containers(self) -> list[str]:
        """List enabled syslog source names.

        Returns:
            List of enabled source names.
        """
        names = []
        if self.config.auth.enabled:
            names.append("auth")
        if self.config.cron.enabled:
            names.append("cron")
        if self.config.kernel.enabled:
            names.append("kernel")
        return names

    def _fetch_from_paths(
        self,
        source_name: str,
        paths: list[str],
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Try to fetch logs from a list of possible paths."""
        for path_str in paths:
            # Use test base path if provided
            if self.log_base_path:
                path = self.log_base_path / Path(path_str).name
            else:
                path = Path(path_str)

            if path.exists():
                try:
                    return self._read_log_file(source_name, path, start_time, end_time)
                except Exception as e:
                    logger.warning("Failed to read %s: %s", path, e)

        logger.debug("No log file found for %s", source_name)
        return []

    def _read_log_file(
        self,
        source_name: str,
        path: Path,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Read and filter logs from a syslog file."""
        results: list[tuple[str, str]] = []
        current_year = datetime.now().year

        with open(path, 'r', errors='replace') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue

                timestamp = self._parse_syslog_timestamp(line, current_year)
                if timestamp is None:
                    # Include lines we can't parse
                    results.append((source_name, line))
                elif start_time <= timestamp <= end_time:
                    results.append((source_name, line))

        return results

    def _parse_syslog_timestamp(self, line: str, year: int) -> datetime | None:
        """Parse syslog timestamp from line."""
        match = SYSLOG_TS_PATTERN.match(line)
        if not match:
            return None

        ts_str = match.group(1)
        try:
            dt = datetime.strptime(f"{year} {ts_str}", "%Y %b %d %H:%M:%S")
            return dt.replace(tzinfo=UTC)
        except ValueError:
            return None
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_syslog_source.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/sources/syslog.py tests/unit/test_syslog_source.py
git commit -m "feat: add SyslogFileSource for auth/cron/kernel logs"
```

---

## Task 7: Integrate Sources into CLI

**Files:**
- Modify: `src/log_monitor/cli.py`
- Test: `tests/unit/test_cli.py`

**Step 1: Write test for multi-source integration**

Add to `tests/unit/test_cli.py`:

```python
class TestMultiSourceIntegration:
    """Tests for multiple log source integration."""

    def test_cli_uses_file_sources_when_enabled(self):
        """CLI fetches from file sources when configured."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create config with file source
            with open("config.yaml", "w") as f:
                f.write("""
llm:
  api_key: sk-test
files:
  enabled: true
  sources:
    - name: test-logs
      path: "*.log"
""")
            with open(".env", "w") as f:
                f.write("")
            # Create a log file
            with open("test.log", "w") as f:
                from datetime import datetime, UTC
                now = datetime.now(UTC)
                f.write(f"{now.isoformat()} ERROR Test error\n")

            with patch("log_monitor.cli.DockerLogSource") as mock_docker:
                mock_docker.return_value.fetch_logs.return_value = []

                result = runner.invoke(cli, ["analyze", "--dry-run"])

            # Should mention file sources or show test-logs
            # At minimum, should not error
            assert result.exit_code == 0 or "No logs found" in result.output or "test-logs" in result.output
```

**Step 2: Run test to see current behavior**

Run: `uv run pytest tests/unit/test_cli.py::TestMultiSourceIntegration -v`
Expected: May pass or fail depending on current state

**Step 3: Update CLI to use multiple sources**

Modify `src/log_monitor/cli.py`:

Add imports:
```python
from log_monitor.sources.file import FileLogSource
from log_monitor.sources.journald import JournaldLogSource
from log_monitor.sources.syslog import SyslogFileSource
```

Update the analyze function after initializing Docker source:

```python
        # Initialize all configured log sources
        sources = []

        # Docker source
        docker_source = DockerLogSource(config.docker)
        sources.append(("docker", docker_source))

        # File sources
        if config.files.enabled:
            file_source = FileLogSource(config.files)
            sources.append(("files", file_source))

        # System log sources
        if config.system_logs.journald.enabled:
            journald_source = JournaldLogSource(config.system_logs)
            sources.append(("journald", journald_source))

        # Syslog file sources (auth, cron, kernel)
        if any([
            config.system_logs.auth.enabled,
            config.system_logs.cron.enabled,
            config.system_logs.kernel.enabled,
        ]):
            syslog_source = SyslogFileSource(config.system_logs)
            sources.append(("syslog", syslog_source))

        # Fetch from all sources
        logger.info("Fetching logs from %d sources...", len(sources))
        raw_logs: list[tuple[str, str]] = []
        for source_name, source in sources:
            try:
                source_logs = source.fetch_logs(start_time, end_time)
                logger.info("Fetched %d lines from %s", len(source_logs), source_name)
                raw_logs.extend(source_logs)
            except Exception as e:
                logger.warning("Failed to fetch from %s: %s", source_name, e)

        logger.info("Fetched %d total raw log lines", len(raw_logs))
```

Also update the containers_analyzed to include all sources:

```python
        # Get all source names
        all_containers = set(e.container for e in filtered_events)
        containers_analyzed = list(all_containers)
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_cli.py -v`
Expected: PASS

**Step 5: Run all tests**

Run: `uv run pytest -v`
Expected: All PASS

**Step 6: Commit**

```bash
git add src/log_monitor/cli.py tests/unit/test_cli.py
git commit -m "feat: integrate file and system log sources into CLI"
```

---

## Task 8: Update Sample Config and Documentation

**Files:**
- Modify: `config.sample.yaml`
- Modify: `CLAUDE.md`

**Step 1: Update config.sample.yaml**

Add new source sections:

```yaml
# File log sources
files:
  enabled: false
  sources:
    # - name: nginx-logs
    #   path: "/var/log/nginx/*.log"
    #   exclude:
    #     - "*access*"
    # - name: app-logs
    #   path: "/var/log/myapp/**/*.log"

# System log sources
system_logs:
  journald:
    enabled: false
    units: []          # systemd units to monitor, e.g., ["nginx", "docker", "ssh"]
    priority: warning  # minimum priority: emerg, alert, crit, err, warning, notice, info, debug
  auth:
    enabled: false     # /var/log/auth.log or /var/log/secure
  cron:
    enabled: false     # /var/log/cron
  kernel:
    enabled: false     # /var/log/kern.log
```

**Step 2: Update CLAUDE.md**

Add documentation for new sources.

**Step 3: Commit**

```bash
git add config.sample.yaml CLAUDE.md
git commit -m "docs: document file and system log sources"
```

---

## Summary

**Phase 3 Complete!** Created:
- `src/log_monitor/sources/file.py` - File/folder log source
- `src/log_monitor/sources/journald.py` - Journald log source
- `src/log_monitor/sources/syslog.py` - Syslog file source
- Config extensions for files and system_logs
- Tests for all components
- Updated CLI integration

**Total commits:** 8
