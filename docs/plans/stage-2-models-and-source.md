# Stage 2: Data Models & Log Source

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Define core data models and implement Docker log source adapter.

**Success Criteria:** Can fetch logs from Docker containers for a time window, tests pass.

---

## Task 2.1: Define Data Models

**Files:**
- Create: `src/log_monitor/models.py`
- Create: `tests/unit/test_models.py`

**Step 1: Write the failing test**

Write to `tests/unit/test_models.py`:

```python
"""Tests for data models."""

from datetime import datetime, timezone

from log_monitor.models import LogEvent, Episode, Chunk, ChunkSummary


class TestLogEvent:
    """Test LogEvent model."""

    def test_create_log_event(self) -> None:
        """Can create a LogEvent with all fields."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
            container="nginx",
            level="ERROR",
            message="Connection refused",
            raw_lines=["2025-11-29T10:00:00Z ERROR Connection refused"],
        )

        assert event.container == "nginx"
        assert event.level == "ERROR"
        assert event.message == "Connection refused"
        assert len(event.raw_lines) == 1

    def test_log_event_with_multiline(self) -> None:
        """LogEvent can hold multi-line messages."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
            container="app",
            level="ERROR",
            message="Exception occurred\n  at function()\n  at main()",
            raw_lines=[
                "2025-11-29T10:00:00Z ERROR Exception occurred",
                "  at function()",
                "  at main()",
            ],
        )

        assert len(event.raw_lines) == 3
        assert "at function()" in event.message


class TestEpisode:
    """Test Episode model."""

    def test_create_episode(self) -> None:
        """Can create an Episode with events."""
        events = [
            LogEvent(
                timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
                container="app",
                level="INFO",
                message="Starting",
                raw_lines=["line1"],
            ),
            LogEvent(
                timestamp=datetime(2025, 11, 29, 10, 0, 5, tzinfo=timezone.utc),
                container="app",
                level="INFO",
                message="Ready",
                raw_lines=["line2"],
            ),
        ]

        episode = Episode(
            events=events,
            start_time=events[0].timestamp,
            end_time=events[-1].timestamp,
            container="app",
        )

        assert len(episode.events) == 2
        assert episode.container == "app"

    def test_episode_event_count(self) -> None:
        """Episode tracks event count."""
        events = [
            LogEvent(
                timestamp=datetime(2025, 11, 29, 10, 0, i, tzinfo=timezone.utc),
                container="app",
                level="INFO",
                message=f"Event {i}",
                raw_lines=[f"line{i}"],
            )
            for i in range(5)
        ]

        episode = Episode(
            events=events,
            start_time=events[0].timestamp,
            end_time=events[-1].timestamp,
            container="app",
        )

        assert episode.event_count == 5


class TestChunk:
    """Test Chunk model."""

    def test_create_chunk(self) -> None:
        """Can create a Chunk with episodes."""
        event = LogEvent(
            timestamp=datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
            container="app",
            level="INFO",
            message="Test",
            raw_lines=["line"],
        )
        episode = Episode(
            events=[event],
            start_time=event.timestamp,
            end_time=event.timestamp,
            container="app",
        )

        chunk = Chunk(episodes=[episode], estimated_tokens=100)

        assert len(chunk.episodes) == 1
        assert chunk.estimated_tokens == 100


class TestChunkSummary:
    """Test ChunkSummary model."""

    def test_create_chunk_summary(self) -> None:
        """Can create a ChunkSummary."""
        summary = ChunkSummary(
            summary="System running normally",
            incidents=[{"type": "error", "message": "Connection timeout"}],
            warnings=[{"type": "warn", "message": "High memory"}],
            notable_successes=[{"type": "recovery", "message": "Reconnected"}],
        )

        assert summary.summary == "System running normally"
        assert len(summary.incidents) == 1
        assert len(summary.warnings) == 1
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_models.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'log_monitor.models'`

**Step 3: Write models implementation**

Write to `src/log_monitor/models.py`:

```python
"""Core data models for log processing."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class LogEvent:
    """A single log event, possibly reconstructed from multiple lines."""

    timestamp: datetime
    container: str
    level: str
    message: str
    raw_lines: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Normalize level to uppercase."""
        self.level = self.level.upper()


@dataclass
class Episode:
    """A coherent group of related log events."""

    events: list[LogEvent]
    start_time: datetime
    end_time: datetime
    container: str

    @property
    def event_count(self) -> int:
        """Number of events in this episode."""
        return len(self.events)

    @property
    def duration_seconds(self) -> float:
        """Duration of episode in seconds."""
        return (self.end_time - self.start_time).total_seconds()


@dataclass
class Chunk:
    """A token-safe group of episodes for LLM processing."""

    episodes: list[Episode]
    estimated_tokens: int

    @property
    def total_events(self) -> int:
        """Total events across all episodes."""
        return sum(ep.event_count for ep in self.episodes)


@dataclass
class ChunkSummary:
    """LLM-generated summary of a chunk."""

    summary: str
    incidents: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    notable_successes: list[dict[str, Any]] = field(default_factory=list)
```

**Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_models.py -v
```

Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/log_monitor/models.py tests/unit/test_models.py
git commit -m "feat: add core data models (LogEvent, Episode, Chunk)"
```

---

## Task 2.2: Create Abstract Log Source Interface

**Files:**
- Create: `src/log_monitor/sources/__init__.py`
- Create: `src/log_monitor/sources/base.py`

**Step 1: Create sources directory**

```bash
mkdir -p src/log_monitor/sources
```

**Step 2: Write base interface**

Write to `src/log_monitor/sources/__init__.py`:

```python
"""Log source adapters."""

from log_monitor.sources.base import LogSource

__all__ = ["LogSource"]
```

Write to `src/log_monitor/sources/base.py`:

```python
"""Abstract base class for log sources."""

from abc import ABC, abstractmethod
from datetime import datetime


class LogSource(ABC):
    """Abstract interface for log sources.

    Implementations fetch raw log lines from various backends
    (Docker, journald, Loki, etc.) for a given time window.
    """

    @abstractmethod
    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch raw log lines for the given time window.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (container_name, log_line) tuples.
            Each log_line includes timestamp from the source.
        """
        pass

    @abstractmethod
    def list_containers(self) -> list[str]:
        """List available containers/sources.

        Returns:
            List of container/source names.
        """
        pass
```

**Step 3: Commit**

```bash
git add src/log_monitor/sources/
git commit -m "feat: add abstract LogSource interface"
```

---

## Task 2.3: Implement Docker Log Source

**Files:**
- Create: `src/log_monitor/sources/docker.py`
- Create: `tests/unit/test_docker_source.py`
- Create: `tests/integration/test_docker_source.py`

**Step 1: Write unit test (mocked)**

Write to `tests/unit/test_docker_source.py`:

```python
"""Unit tests for Docker log source (mocked)."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import DockerConfig, ContainersConfig
from log_monitor.sources.docker import DockerLogSource


class TestDockerLogSource:
    """Test DockerLogSource with mocked Docker client."""

    @pytest.fixture
    def docker_config(self) -> DockerConfig:
        """Create Docker config for testing."""
        return DockerConfig(
            containers=ContainersConfig(include=[], exclude=["watchtower"])
        )

    @pytest.fixture
    def mock_docker_client(self) -> MagicMock:
        """Create mock Docker client."""
        client = MagicMock()

        # Mock container
        container1 = MagicMock()
        container1.name = "nginx"
        container1.logs.return_value = b"2025-11-29T10:00:00.000000000Z INFO Request received\n2025-11-29T10:00:01.000000000Z INFO Request completed\n"

        container2 = MagicMock()
        container2.name = "watchtower"  # Should be excluded

        container3 = MagicMock()
        container3.name = "postgres"
        container3.logs.return_value = b"2025-11-29T10:00:00.000000000Z LOG database ready\n"

        client.containers.list.return_value = [container1, container2, container3]

        return client

    def test_fetch_logs_excludes_containers(
        self, docker_config: DockerConfig, mock_docker_client: MagicMock
    ) -> None:
        """Excluded containers are not queried."""
        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(docker_config)
            start = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            end = datetime(2025, 11, 29, 11, 0, 0, tzinfo=timezone.utc)

            logs = source.fetch_logs(start, end)

        # Should have logs from nginx and postgres, not watchtower
        containers = {container for container, _ in logs}
        assert "nginx" in containers
        assert "postgres" in containers
        assert "watchtower" not in containers

    def test_fetch_logs_returns_tuples(
        self, docker_config: DockerConfig, mock_docker_client: MagicMock
    ) -> None:
        """Logs are returned as (container, line) tuples."""
        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(docker_config)
            start = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            end = datetime(2025, 11, 29, 11, 0, 0, tzinfo=timezone.utc)

            logs = source.fetch_logs(start, end)

        assert len(logs) > 0
        for container, line in logs:
            assert isinstance(container, str)
            assert isinstance(line, str)
            assert len(line) > 0

    def test_list_containers(
        self, docker_config: DockerConfig, mock_docker_client: MagicMock
    ) -> None:
        """Lists available containers respecting filters."""
        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(docker_config)
            containers = source.list_containers()

        assert "nginx" in containers
        assert "postgres" in containers
        assert "watchtower" not in containers

    def test_include_filter_limits_containers(
        self, mock_docker_client: MagicMock
    ) -> None:
        """Include filter limits which containers are queried."""
        config = DockerConfig(
            containers=ContainersConfig(include=["nginx"], exclude=[])
        )

        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(config)
            containers = source.list_containers()

        assert containers == ["nginx"]
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_docker_source.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'log_monitor.sources.docker'`

**Step 3: Write Docker source implementation**

Write to `src/log_monitor/sources/docker.py`:

```python
"""Docker log source implementation."""

from datetime import datetime

import docker
from docker.models.containers import Container

from log_monitor.config import DockerConfig
from log_monitor.sources.base import LogSource


class DockerLogSource(LogSource):
    """Fetches logs from local Docker containers."""

    def __init__(self, config: DockerConfig) -> None:
        """Initialize Docker log source.

        Args:
            config: Docker configuration with container filters.
        """
        self.config = config
        self._client = docker.from_env()

    def _should_include_container(self, container: Container) -> bool:
        """Check if container should be included based on config."""
        name = container.name

        # Check exclude list first
        if name in self.config.containers.exclude:
            return False

        # If include list is empty, include all (except excluded)
        if not self.config.containers.include:
            return True

        # Otherwise, only include if in include list
        return name in self.config.containers.include

    def _get_containers(self) -> list[Container]:
        """Get list of containers to query."""
        all_containers = self._client.containers.list()
        return [c for c in all_containers if self._should_include_container(c)]

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch raw log lines for the given time window.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (container_name, log_line) tuples.
        """
        results: list[tuple[str, str]] = []
        containers = self._get_containers()

        for container in containers:
            try:
                # Docker expects Unix timestamps
                logs_bytes = container.logs(
                    since=start_time,
                    until=end_time,
                    timestamps=True,
                    stream=False,
                )

                # Decode and split into lines
                if isinstance(logs_bytes, bytes):
                    logs_text = logs_bytes.decode("utf-8", errors="replace")
                else:
                    logs_text = logs_bytes

                for line in logs_text.splitlines():
                    if line.strip():
                        results.append((container.name, line))

            except Exception as e:
                # Log error but continue with other containers
                results.append(
                    (container.name, f"ERROR: Failed to fetch logs: {e}")
                )

        return results

    def list_containers(self) -> list[str]:
        """List available containers respecting filters.

        Returns:
            List of container names.
        """
        containers = self._get_containers()
        return [c.name for c in containers]
```

**Step 4: Update sources __init__.py**

Update `src/log_monitor/sources/__init__.py`:

```python
"""Log source adapters."""

from log_monitor.sources.base import LogSource
from log_monitor.sources.docker import DockerLogSource

__all__ = ["LogSource", "DockerLogSource"]
```

**Step 5: Run unit tests to verify they pass**

```bash
uv run pytest tests/unit/test_docker_source.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/sources/ tests/unit/test_docker_source.py
git commit -m "feat: add Docker log source with container filtering"
```

---

## Task 2.4: Write Integration Test for Docker Source

**Files:**
- Create: `tests/integration/test_docker_source.py`

**Step 1: Write integration test**

Write to `tests/integration/test_docker_source.py`:

```python
"""Integration tests for Docker log source.

These tests require Docker to be running and accessible.
Skip if Docker is not available.
"""

from datetime import datetime, timezone, timedelta

import pytest

try:
    import docker
    DOCKER_AVAILABLE = True
    try:
        docker.from_env().ping()
    except Exception:
        DOCKER_AVAILABLE = False
except ImportError:
    DOCKER_AVAILABLE = False

from log_monitor.config import DockerConfig, ContainersConfig
from log_monitor.sources.docker import DockerLogSource


@pytest.mark.skipif(not DOCKER_AVAILABLE, reason="Docker not available")
class TestDockerLogSourceIntegration:
    """Integration tests requiring Docker daemon."""

    @pytest.fixture
    def docker_config(self) -> DockerConfig:
        """Create Docker config for testing."""
        return DockerConfig(containers=ContainersConfig(include=[], exclude=[]))

    def test_list_containers_returns_running(
        self, docker_config: DockerConfig
    ) -> None:
        """Lists currently running containers."""
        source = DockerLogSource(docker_config)
        containers = source.list_containers()

        # Should be a list (may be empty if no containers running)
        assert isinstance(containers, list)

    def test_fetch_logs_returns_list(self, docker_config: DockerConfig) -> None:
        """Fetches logs and returns list of tuples."""
        source = DockerLogSource(docker_config)

        # Fetch logs for last hour
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=1)

        logs = source.fetch_logs(start, end)

        assert isinstance(logs, list)
        for item in logs:
            assert isinstance(item, tuple)
            assert len(item) == 2
            container, line = item
            assert isinstance(container, str)
            assert isinstance(line, str)
```

**Step 2: Run integration test**

```bash
uv run pytest tests/integration/test_docker_source.py -v
```

Expected: Tests PASS (or skip if Docker not available)

**Step 3: Commit**

```bash
git add tests/integration/test_docker_source.py
git commit -m "test: add Docker source integration tests"
```

---

## Stage 2 Complete Checklist

- [ ] Data models defined (LogEvent, Episode, Chunk, ChunkSummary)
- [ ] Abstract LogSource interface created
- [ ] DockerLogSource implementation complete
- [ ] Container include/exclude filtering works
- [ ] Unit tests pass with mocked Docker client
- [ ] Integration tests pass (or skip if no Docker)

**Next:** Proceed to [Stage 3: Log Processing](stage-3-processing.md)
