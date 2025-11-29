# Stage 3: Log Processing

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Implement log parsing, filtering, episode grouping, and token-safe chunking.

**Success Criteria:** Can transform raw log lines into chunked episodes ready for LLM.

---

## Task 3.1: Implement Log Parser

**Files:**
- Create: `src/log_monitor/processing/__init__.py`
- Create: `src/log_monitor/processing/parser.py`
- Create: `tests/unit/test_parser.py`

**Step 1: Create processing directory**

```bash
mkdir -p src/log_monitor/processing
```

**Step 2: Write the failing test**

Write to `tests/unit/test_parser.py`:

```python
"""Tests for log parsing and multi-line reconstruction."""

from datetime import datetime, timezone

import pytest

from log_monitor.processing.parser import LogParser


class TestLogParser:
    """Test log parsing functionality."""

    @pytest.fixture
    def parser(self) -> LogParser:
        """Create parser instance."""
        return LogParser()

    def test_parse_single_line_docker_format(self, parser: LogParser) -> None:
        """Parses standard Docker log format."""
        lines = [("nginx", "2025-11-29T10:00:00.000000000Z INFO Request received")]

        events = parser.parse(lines)

        assert len(events) == 1
        assert events[0].container == "nginx"
        assert events[0].level == "INFO"
        assert events[0].message == "Request received"
        assert events[0].timestamp.year == 2025

    def test_parse_multiline_stack_trace(self, parser: LogParser) -> None:
        """Reconstructs multi-line stack traces into single event."""
        lines = [
            ("app", "2025-11-29T10:00:00.000000000Z ERROR Exception occurred"),
            ("app", "  at connectDB (db.js:42)"),
            ("app", "  at init (server.js:15)"),
            ("app", "2025-11-29T10:00:01.000000000Z INFO Retry attempt"),
        ]

        events = parser.parse(lines)

        assert len(events) == 2
        # First event should contain the stack trace
        assert events[0].level == "ERROR"
        assert "Exception occurred" in events[0].message
        assert "at connectDB" in events[0].message
        assert len(events[0].raw_lines) == 3
        # Second event is separate
        assert events[1].level == "INFO"

    def test_parse_preserves_json_payloads(self, parser: LogParser) -> None:
        """Multi-line JSON is preserved in single event."""
        lines = [
            ("api", "2025-11-29T10:00:00.000000000Z DEBUG Request body:"),
            ("api", '{'),
            ("api", '  "user": "test",'),
            ("api", '  "action": "login"'),
            ("api", '}'),
            ("api", "2025-11-29T10:00:01.000000000Z INFO Processed"),
        ]

        events = parser.parse(lines)

        assert len(events) == 2
        assert events[0].level == "DEBUG"
        assert '"user"' in events[0].message
        assert len(events[0].raw_lines) == 5

    def test_parse_extracts_log_levels(self, parser: LogParser) -> None:
        """Correctly extracts various log level formats."""
        lines = [
            ("a", "2025-11-29T10:00:00.000000000Z DEBUG debug message"),
            ("a", "2025-11-29T10:00:01.000000000Z INFO info message"),
            ("a", "2025-11-29T10:00:02.000000000Z WARN warning message"),
            ("a", "2025-11-29T10:00:03.000000000Z WARNING also warning"),
            ("a", "2025-11-29T10:00:04.000000000Z ERROR error message"),
        ]

        events = parser.parse(lines)

        levels = [e.level for e in events]
        assert levels == ["DEBUG", "INFO", "WARN", "WARNING", "ERROR"]

    def test_parse_handles_no_level(self, parser: LogParser) -> None:
        """Logs without explicit level default to INFO."""
        lines = [
            ("db", "2025-11-29T10:00:00.000000000Z database ready to accept connections"),
        ]

        events = parser.parse(lines)

        assert events[0].level == "INFO"

    def test_parse_empty_input(self, parser: LogParser) -> None:
        """Empty input returns empty list."""
        events = parser.parse([])
        assert events == []

    def test_parse_groups_by_container(self, parser: LogParser) -> None:
        """Events maintain their container association."""
        lines = [
            ("nginx", "2025-11-29T10:00:00.000000000Z INFO Request 1"),
            ("postgres", "2025-11-29T10:00:00.000000000Z LOG Query executed"),
            ("nginx", "2025-11-29T10:00:01.000000000Z INFO Request 2"),
        ]

        events = parser.parse(lines)

        assert len(events) == 3
        assert events[0].container == "nginx"
        assert events[1].container == "postgres"
        assert events[2].container == "nginx"
```

**Step 3: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_parser.py -v
```

Expected: FAIL with `ModuleNotFoundError`

**Step 4: Write parser implementation**

Write to `src/log_monitor/processing/__init__.py`:

```python
"""Log processing pipeline components."""

from log_monitor.processing.parser import LogParser

__all__ = ["LogParser"]
```

Write to `src/log_monitor/processing/parser.py`:

```python
"""Log parsing and multi-line event reconstruction."""

import re
from datetime import datetime, timezone

from log_monitor.models import LogEvent


# Docker timestamp format: 2025-11-29T10:00:00.000000000Z
DOCKER_TIMESTAMP_PATTERN = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.?\d*Z?)\s*(.*)"
)

# Log level patterns
LOG_LEVEL_PATTERN = re.compile(
    r"^(DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\b\s*(.*)",
    re.IGNORECASE,
)


class LogParser:
    """Parses raw log lines into structured LogEvent objects.

    Handles:
    - Docker timestamp format
    - Multi-line log reconstruction (stack traces, JSON)
    - Log level extraction
    """

    def parse(self, lines: list[tuple[str, str]]) -> list[LogEvent]:
        """Parse raw log lines into LogEvent objects.

        Args:
            lines: List of (container_name, log_line) tuples.

        Returns:
            List of reconstructed LogEvent objects.
        """
        if not lines:
            return []

        events: list[LogEvent] = []
        current_event: dict | None = None

        for container, line in lines:
            # Try to match timestamp (indicates new log entry)
            ts_match = DOCKER_TIMESTAMP_PATTERN.match(line)

            if ts_match:
                # Save previous event if exists
                if current_event is not None:
                    events.append(self._finalize_event(current_event))

                # Start new event
                timestamp_str = ts_match.group(1)
                remainder = ts_match.group(2).strip()

                current_event = {
                    "timestamp": self._parse_timestamp(timestamp_str),
                    "container": container,
                    "remainder": remainder,
                    "raw_lines": [line],
                }
            elif current_event is not None:
                # Continuation line - append to current event
                if current_event["container"] == container:
                    current_event["raw_lines"].append(line)
                else:
                    # Different container, treat as new event
                    events.append(self._finalize_event(current_event))
                    current_event = {
                        "timestamp": datetime.now(timezone.utc),
                        "container": container,
                        "remainder": line,
                        "raw_lines": [line],
                    }

        # Don't forget the last event
        if current_event is not None:
            events.append(self._finalize_event(current_event))

        return events

    def _parse_timestamp(self, ts_str: str) -> datetime:
        """Parse Docker timestamp string to datetime."""
        # Handle nanosecond precision by truncating
        # Docker: 2025-11-29T10:00:00.000000000Z
        if "." in ts_str:
            base, frac = ts_str.split(".")
            # Keep only 6 digits for microseconds
            frac = frac.rstrip("Z")[:6].ljust(6, "0")
            ts_str = f"{base}.{frac}Z"

        try:
            return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(timezone.utc)

    def _finalize_event(self, event_data: dict) -> LogEvent:
        """Convert accumulated event data into LogEvent."""
        remainder = event_data["remainder"]

        # Try to extract log level
        level_match = LOG_LEVEL_PATTERN.match(remainder)
        if level_match:
            level = level_match.group(1).upper()
            message = level_match.group(2)
        else:
            level = "INFO"
            message = remainder

        # Include continuation lines in message
        if len(event_data["raw_lines"]) > 1:
            continuation_lines = event_data["raw_lines"][1:]
            message = message + "\n" + "\n".join(continuation_lines)

        return LogEvent(
            timestamp=event_data["timestamp"],
            container=event_data["container"],
            level=level,
            message=message,
            raw_lines=event_data["raw_lines"],
        )
```

**Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_parser.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/processing/ tests/unit/test_parser.py
git commit -m "feat: add log parser with multi-line reconstruction"
```

---

## Task 3.2: Implement Log Filters

**Files:**
- Create: `src/log_monitor/processing/filters.py`
- Create: `tests/unit/test_filters.py`

**Step 1: Write the failing test**

Write to `tests/unit/test_filters.py`:

```python
"""Tests for log filtering."""

from datetime import datetime, timezone

import pytest

from log_monitor.config import FiltersConfig
from log_monitor.models import LogEvent
from log_monitor.processing.filters import LogFilter


class TestLogFilter:
    """Test log filtering functionality."""

    @pytest.fixture
    def make_event(self):
        """Factory for creating test events."""
        def _make(level: str, message: str, container: str = "app") -> LogEvent:
            return LogEvent(
                timestamp=datetime.now(timezone.utc),
                container=container,
                level=level,
                message=message,
                raw_lines=[f"2025-11-29T10:00:00Z {level} {message}"],
            )
        return _make

    def test_filter_by_min_level_info(self, make_event) -> None:
        """INFO min level filters out DEBUG."""
        config = FiltersConfig(min_level="INFO", exclude_patterns=[])
        filter = LogFilter(config)

        events = [
            make_event("DEBUG", "debug msg"),
            make_event("INFO", "info msg"),
            make_event("WARN", "warn msg"),
            make_event("ERROR", "error msg"),
        ]

        filtered = filter.apply(events)

        levels = [e.level for e in filtered]
        assert "DEBUG" not in levels
        assert "INFO" in levels
        assert "WARN" in levels
        assert "ERROR" in levels

    def test_filter_by_min_level_warn(self, make_event) -> None:
        """WARN min level filters out DEBUG and INFO."""
        config = FiltersConfig(min_level="WARN", exclude_patterns=[])
        filter = LogFilter(config)

        events = [
            make_event("DEBUG", "debug msg"),
            make_event("INFO", "info msg"),
            make_event("WARN", "warn msg"),
            make_event("ERROR", "error msg"),
        ]

        filtered = filter.apply(events)

        levels = [e.level for e in filtered]
        assert levels == ["WARN", "ERROR"]

    def test_filter_by_pattern(self, make_event) -> None:
        """Exclude patterns filter out matching messages."""
        config = FiltersConfig(
            min_level="DEBUG",
            exclude_patterns=["health.?check", "heartbeat"],
        )
        filter = LogFilter(config)

        events = [
            make_event("INFO", "healthcheck passed"),
            make_event("INFO", "health check ok"),
            make_event("DEBUG", "heartbeat received"),
            make_event("INFO", "actual log message"),
            make_event("ERROR", "connection failed"),
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 2
        messages = [e.message for e in filtered]
        assert "actual log message" in messages
        assert "connection failed" in messages

    def test_filter_empty_patterns(self, make_event) -> None:
        """No exclude patterns keeps all events (after level filter)."""
        config = FiltersConfig(min_level="INFO", exclude_patterns=[])
        filter = LogFilter(config)

        events = [
            make_event("INFO", "message 1"),
            make_event("INFO", "message 2"),
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 2

    def test_filter_empty_input(self) -> None:
        """Empty input returns empty output."""
        config = FiltersConfig(min_level="INFO", exclude_patterns=[])
        filter = LogFilter(config)

        filtered = filter.apply([])

        assert filtered == []
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_filters.py -v
```

Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write filters implementation**

Write to `src/log_monitor/processing/filters.py`:

```python
"""Log filtering based on level and patterns."""

import re

from log_monitor.config import FiltersConfig
from log_monitor.models import LogEvent


# Log level hierarchy (higher number = more severe)
LEVEL_HIERARCHY = {
    "DEBUG": 0,
    "INFO": 1,
    "WARN": 2,
    "WARNING": 2,
    "ERROR": 3,
    "FATAL": 4,
    "CRITICAL": 4,
}


class LogFilter:
    """Filters log events based on configuration.

    Supports:
    - Minimum log level filtering
    - Regex pattern exclusion
    """

    def __init__(self, config: FiltersConfig) -> None:
        """Initialize filter with configuration.

        Args:
            config: Filter configuration.
        """
        self.config = config
        self.min_level_value = LEVEL_HIERARCHY.get(
            config.min_level.upper(), 1
        )

        # Pre-compile exclude patterns
        self.exclude_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in config.exclude_patterns
        ]

    def apply(self, events: list[LogEvent]) -> list[LogEvent]:
        """Apply filters to list of events.

        Args:
            events: List of log events.

        Returns:
            Filtered list of events.
        """
        return [e for e in events if self._should_keep(e)]

    def _should_keep(self, event: LogEvent) -> bool:
        """Check if event passes all filters."""
        # Check log level
        event_level = LEVEL_HIERARCHY.get(event.level.upper(), 1)
        if event_level < self.min_level_value:
            return False

        # Check exclude patterns
        for pattern in self.exclude_patterns:
            if pattern.search(event.message):
                return False

        return True
```

**Step 4: Update processing __init__.py**

Update `src/log_monitor/processing/__init__.py`:

```python
"""Log processing pipeline components."""

from log_monitor.processing.parser import LogParser
from log_monitor.processing.filters import LogFilter

__all__ = ["LogParser", "LogFilter"]
```

**Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_filters.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/processing/filters.py tests/unit/test_filters.py
git commit -m "feat: add log filtering by level and patterns"
```

---

## Task 3.3: Implement Episode Builder

**Files:**
- Create: `src/log_monitor/processing/episode.py`
- Create: `tests/unit/test_episode.py`

**Step 1: Write the failing test**

Write to `tests/unit/test_episode.py`:

```python
"""Tests for episode building."""

from datetime import datetime, timezone, timedelta

import pytest

from log_monitor.config import EpisodeConfig
from log_monitor.models import LogEvent, Episode
from log_monitor.processing.episode import EpisodeBuilder


class TestEpisodeBuilder:
    """Test episode grouping functionality."""

    @pytest.fixture
    def config(self) -> EpisodeConfig:
        """Create episode config for testing."""
        return EpisodeConfig(time_gap_minutes=5, max_events_per_episode=100)

    @pytest.fixture
    def make_event(self):
        """Factory for creating test events with specific timestamps."""
        def _make(
            minutes_offset: int,
            container: str = "app",
            level: str = "INFO",
            message: str = "test message",
        ) -> LogEvent:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            ts = base + timedelta(minutes=minutes_offset)
            return LogEvent(
                timestamp=ts,
                container=container,
                level=level,
                message=message,
                raw_lines=[f"{ts.isoformat()} {level} {message}"],
            )
        return _make

    def test_groups_events_within_time_window(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """Events within time gap are grouped together."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0),  # 10:00
            make_event(1),  # 10:01
            make_event(2),  # 10:02
        ]

        episodes = builder.build(events)

        assert len(episodes) == 1
        assert episodes[0].event_count == 3

    def test_splits_on_time_gap(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """New episode starts after time gap exceeded."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0),   # 10:00 - episode 1
            make_event(1),   # 10:01 - episode 1
            make_event(10),  # 10:10 - episode 2 (5+ min gap)
            make_event(11),  # 10:11 - episode 2
        ]

        episodes = builder.build(events)

        assert len(episodes) == 2
        assert episodes[0].event_count == 2
        assert episodes[1].event_count == 2

    def test_splits_on_container_change(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """New episode starts when container changes."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0, container="nginx"),
            make_event(1, container="nginx"),
            make_event(2, container="postgres"),  # different container
            make_event(3, container="postgres"),
        ]

        episodes = builder.build(events)

        assert len(episodes) == 2
        assert episodes[0].container == "nginx"
        assert episodes[1].container == "postgres"

    def test_splits_on_max_events(self, make_event) -> None:
        """New episode starts when max events reached."""
        config = EpisodeConfig(time_gap_minutes=5, max_events_per_episode=3)
        builder = EpisodeBuilder(config)

        events = [make_event(i) for i in range(7)]  # 7 events

        episodes = builder.build(events)

        assert len(episodes) == 3
        assert episodes[0].event_count == 3
        assert episodes[1].event_count == 3
        assert episodes[2].event_count == 1

    def test_episode_timestamps(
        self, config: EpisodeConfig, make_event
    ) -> None:
        """Episode has correct start and end times."""
        builder = EpisodeBuilder(config)

        events = [
            make_event(0),
            make_event(2),
            make_event(4),
        ]

        episodes = builder.build(events)

        assert episodes[0].start_time == events[0].timestamp
        assert episodes[0].end_time == events[-1].timestamp

    def test_empty_input(self, config: EpisodeConfig) -> None:
        """Empty input returns empty list."""
        builder = EpisodeBuilder(config)

        episodes = builder.build([])

        assert episodes == []

    def test_single_event(self, config: EpisodeConfig, make_event) -> None:
        """Single event creates single episode."""
        builder = EpisodeBuilder(config)

        events = [make_event(0)]

        episodes = builder.build(events)

        assert len(episodes) == 1
        assert episodes[0].event_count == 1
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_episode.py -v
```

Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write episode builder implementation**

Write to `src/log_monitor/processing/episode.py`:

```python
"""Episode building - grouping related log events."""

from datetime import timedelta

from log_monitor.config import EpisodeConfig
from log_monitor.models import LogEvent, Episode


class EpisodeBuilder:
    """Groups log events into coherent episodes.

    Episode boundaries are triggered by:
    - Time gap exceeding configured threshold
    - Container change
    - Maximum events per episode reached
    """

    def __init__(self, config: EpisodeConfig) -> None:
        """Initialize episode builder.

        Args:
            config: Episode configuration.
        """
        self.config = config
        self.time_gap = timedelta(minutes=config.time_gap_minutes)

    def build(self, events: list[LogEvent]) -> list[Episode]:
        """Build episodes from list of events.

        Args:
            events: List of log events (should be sorted by timestamp).

        Returns:
            List of episodes.
        """
        if not events:
            return []

        episodes: list[Episode] = []
        current_events: list[LogEvent] = []
        current_container: str | None = None

        for event in events:
            should_split = False

            if current_events:
                last_event = current_events[-1]

                # Check time gap
                time_diff = event.timestamp - last_event.timestamp
                if time_diff > self.time_gap:
                    should_split = True

                # Check container change
                if event.container != current_container:
                    should_split = True

                # Check max events
                if len(current_events) >= self.config.max_events_per_episode:
                    should_split = True

            if should_split and current_events:
                episodes.append(self._create_episode(current_events))
                current_events = []

            current_events.append(event)
            current_container = event.container

        # Don't forget the last episode
        if current_events:
            episodes.append(self._create_episode(current_events))

        return episodes

    def _create_episode(self, events: list[LogEvent]) -> Episode:
        """Create an Episode from a list of events."""
        return Episode(
            events=events,
            start_time=events[0].timestamp,
            end_time=events[-1].timestamp,
            container=events[0].container,
        )
```

**Step 4: Update processing __init__.py**

Update `src/log_monitor/processing/__init__.py`:

```python
"""Log processing pipeline components."""

from log_monitor.processing.parser import LogParser
from log_monitor.processing.filters import LogFilter
from log_monitor.processing.episode import EpisodeBuilder

__all__ = ["LogParser", "LogFilter", "EpisodeBuilder"]
```

**Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_episode.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/processing/episode.py tests/unit/test_episode.py
git commit -m "feat: add episode builder for grouping related events"
```

---

## Task 3.4: Implement Token-Safe Chunker

**Files:**
- Create: `src/log_monitor/processing/chunker.py`
- Create: `tests/unit/test_chunker.py`

**Step 1: Write the failing test**

Write to `tests/unit/test_chunker.py`:

```python
"""Tests for token-safe chunking."""

from datetime import datetime, timezone, timedelta

import pytest

from log_monitor.config import ChunkingConfig
from log_monitor.models import LogEvent, Episode, Chunk
from log_monitor.processing.chunker import Chunker


class TestChunker:
    """Test chunking functionality."""

    @pytest.fixture
    def config(self) -> ChunkingConfig:
        """Create chunking config for testing."""
        return ChunkingConfig(max_tokens_per_chunk=1000, overlap_events=2)

    @pytest.fixture
    def make_episode(self):
        """Factory for creating test episodes."""
        def _make(
            event_count: int,
            container: str = "app",
            message_size: int = 50,
        ) -> Episode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            events = []
            for i in range(event_count):
                msg = "x" * message_size
                events.append(LogEvent(
                    timestamp=base + timedelta(seconds=i),
                    container=container,
                    level="INFO",
                    message=msg,
                    raw_lines=[f"timestamp INFO {msg}"],
                ))
            return Episode(
                events=events,
                start_time=events[0].timestamp,
                end_time=events[-1].timestamp,
                container=container,
            )
        return _make

    def test_single_episode_fits_in_chunk(
        self, config: ChunkingConfig, make_episode
    ) -> None:
        """Single small episode creates single chunk."""
        chunker = Chunker(config)
        episodes = [make_episode(5)]

        chunks = chunker.chunk(episodes)

        assert len(chunks) == 1
        assert len(chunks[0].episodes) == 1

    def test_multiple_episodes_fit_in_chunk(
        self, config: ChunkingConfig, make_episode
    ) -> None:
        """Multiple small episodes fit in single chunk."""
        chunker = Chunker(config)
        episodes = [make_episode(3) for _ in range(3)]

        chunks = chunker.chunk(episodes)

        # All should fit in one chunk
        assert len(chunks) == 1
        assert len(chunks[0].episodes) == 3

    def test_splits_when_exceeds_tokens(self, make_episode) -> None:
        """Creates new chunk when token limit exceeded."""
        config = ChunkingConfig(max_tokens_per_chunk=500, overlap_events=0)
        chunker = Chunker(config)

        # Create episodes with large messages
        episodes = [make_episode(10, message_size=100) for _ in range(5)]

        chunks = chunker.chunk(episodes)

        # Should be split into multiple chunks
        assert len(chunks) > 1
        for chunk in chunks:
            assert chunk.estimated_tokens <= 500 or len(chunk.episodes) == 1

    def test_never_splits_episode(self, make_episode) -> None:
        """Episodes are never split across chunks."""
        config = ChunkingConfig(max_tokens_per_chunk=100, overlap_events=0)
        chunker = Chunker(config)

        # Single large episode
        episodes = [make_episode(20, message_size=50)]

        chunks = chunker.chunk(episodes)

        # Even though it exceeds limit, episode stays whole
        assert len(chunks) == 1
        assert chunks[0].episodes[0].event_count == 20

    def test_tracks_estimated_tokens(
        self, config: ChunkingConfig, make_episode
    ) -> None:
        """Chunks have estimated token counts."""
        chunker = Chunker(config)
        episodes = [make_episode(5)]

        chunks = chunker.chunk(episodes)

        assert chunks[0].estimated_tokens > 0

    def test_empty_input(self, config: ChunkingConfig) -> None:
        """Empty input returns empty list."""
        chunker = Chunker(config)

        chunks = chunker.chunk([])

        assert chunks == []
```

**Step 2: Run test to verify it fails**

```bash
uv run pytest tests/unit/test_chunker.py -v
```

Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write chunker implementation**

Write to `src/log_monitor/processing/chunker.py`:

```python
"""Token-safe chunking of episodes."""

import tiktoken

from log_monitor.config import ChunkingConfig
from log_monitor.models import Episode, Chunk


class Chunker:
    """Packs episodes into token-safe chunks.

    Ensures:
    - Episodes are never split across chunks
    - Chunks stay within token limits
    - Optional overlap for context continuity
    """

    def __init__(self, config: ChunkingConfig) -> None:
        """Initialize chunker.

        Args:
            config: Chunking configuration.
        """
        self.config = config
        # Use cl100k_base encoding (used by gpt-4, gpt-3.5-turbo)
        self._encoding = tiktoken.get_encoding("cl100k_base")

    def chunk(self, episodes: list[Episode]) -> list[Chunk]:
        """Chunk episodes into token-safe groups.

        Args:
            episodes: List of episodes to chunk.

        Returns:
            List of chunks.
        """
        if not episodes:
            return []

        chunks: list[Chunk] = []
        current_episodes: list[Episode] = []
        current_tokens = 0

        for episode in episodes:
            episode_tokens = self._estimate_tokens(episode)

            # Check if adding this episode would exceed limit
            would_exceed = (
                current_tokens + episode_tokens > self.config.max_tokens_per_chunk
            )

            if would_exceed and current_episodes:
                # Save current chunk and start new one
                chunks.append(Chunk(
                    episodes=current_episodes,
                    estimated_tokens=current_tokens,
                ))
                current_episodes = []
                current_tokens = 0

            current_episodes.append(episode)
            current_tokens += episode_tokens

        # Don't forget the last chunk
        if current_episodes:
            chunks.append(Chunk(
                episodes=current_episodes,
                estimated_tokens=current_tokens,
            ))

        return chunks

    def _estimate_tokens(self, episode: Episode) -> int:
        """Estimate token count for an episode."""
        # Build text representation
        text_parts = []
        for event in episode.events:
            text_parts.append(
                f"[{event.timestamp.isoformat()}] [{event.container}] "
                f"[{event.level}] {event.message}"
            )

        text = "\n".join(text_parts)
        return len(self._encoding.encode(text))
```

**Step 4: Update processing __init__.py**

Update `src/log_monitor/processing/__init__.py`:

```python
"""Log processing pipeline components."""

from log_monitor.processing.parser import LogParser
from log_monitor.processing.filters import LogFilter
from log_monitor.processing.episode import EpisodeBuilder
from log_monitor.processing.chunker import Chunker

__all__ = ["LogParser", "LogFilter", "EpisodeBuilder", "Chunker"]
```

**Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_chunker.py -v
```

Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/processing/chunker.py tests/unit/test_chunker.py
git commit -m "feat: add token-safe chunker for LLM processing"
```

---

## Stage 3 Complete Checklist

- [ ] LogParser reconstructs multi-line events
- [ ] LogFilter filters by level and patterns
- [ ] EpisodeBuilder groups events into episodes
- [ ] Chunker packs episodes into token-safe chunks
- [ ] All unit tests pass

**Next:** Proceed to [Stage 4: LLM Integration](stage-4-llm.md)
