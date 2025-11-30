# Episode De-duplication Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Reduce LLM API calls by grouping duplicate episodes (same container + first error message) and sending a representative with occurrence count and time range.

**Architecture:** New `EpisodeDeduplicator` processing step sits between `LogFilter` and `Chunker`. It groups episodes by signature (container + first event message), keeps one representative per group, and annotates with occurrence metadata. Downstream components (Chunker, LLM client) format grouped episodes to show count and time range.

**Tech Stack:** Python dataclasses, existing processing pipeline pattern

**Baseline Metrics (from dry run):**
- 162 filtered episodes → 52 chunks (52 LLM calls)
- 280,867 estimated tokens
- $0.0628 estimated cost

---

## Task 1: Add DeduplicatedEpisode Model

**Files:**
- Modify: `src/log_monitor/models.py:43` (after Episode class)
- Test: `tests/unit/test_models.py`

**Step 1: Write the failing test**

Add to `tests/unit/test_models.py`:

```python
class TestDeduplicatedEpisode:
    """Test deduplicated episode model."""

    @pytest.fixture
    def make_episode(self):
        """Factory for creating test episodes."""
        from datetime import UTC, datetime, timedelta

        def _make(minutes_offset: int = 0, container: str = "app") -> Episode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            start = base + timedelta(minutes=minutes_offset)
            end = start + timedelta(seconds=30)
            event = LogEvent(
                timestamp=start,
                container=container,
                level="ERROR",
                message="test error",
                raw_lines=["test"],
            )
            return Episode(
                events=[event],
                start_time=start,
                end_time=end,
                container=container,
            )

        return _make

    def test_from_single_creates_wrapper(self, make_episode) -> None:
        """Single episode creates deduplicated wrapper with count 1."""
        episode = make_episode()

        deduped = DeduplicatedEpisode.from_single(episode)

        assert deduped.occurrence_count == 1
        assert deduped.representative is episode
        assert deduped.first_occurrence == episode.start_time
        assert deduped.last_occurrence == episode.end_time

    def test_container_property_delegates(self, make_episode) -> None:
        """Container property delegates to representative."""
        episode = make_episode(container="nginx")

        deduped = DeduplicatedEpisode.from_single(episode)

        assert deduped.container == "nginx"

    def test_events_property_delegates(self, make_episode) -> None:
        """Events property delegates to representative."""
        episode = make_episode()

        deduped = DeduplicatedEpisode.from_single(episode)

        assert deduped.events == episode.events

    def test_is_duplicate_property(self, make_episode) -> None:
        """is_duplicate returns True when count > 1."""
        episode = make_episode()
        single = DeduplicatedEpisode.from_single(episode)

        assert single.is_duplicate is False

        grouped = DeduplicatedEpisode(
            representative=episode,
            occurrence_count=5,
            first_occurrence=episode.start_time,
            last_occurrence=episode.end_time,
        )
        assert grouped.is_duplicate is True
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_models.py::TestDeduplicatedEpisode -v`
Expected: FAIL with "cannot import name 'DeduplicatedEpisode'"

**Step 3: Write minimal implementation**

Add to `src/log_monitor/models.py` after the `Episode` class:

```python
@dataclass
class DeduplicatedEpisode:
    """An episode or group of duplicate episodes.

    Wraps one or more similar episodes, tracking occurrence count
    and time range for grouped duplicates.
    """

    representative: Episode
    occurrence_count: int
    first_occurrence: datetime
    last_occurrence: datetime

    @property
    def container(self) -> str:
        """Container name (delegates to representative)."""
        return self.representative.container

    @property
    def events(self) -> list[LogEvent]:
        """Events from representative episode."""
        return self.representative.events

    @property
    def is_duplicate(self) -> bool:
        """True if this represents multiple occurrences."""
        return self.occurrence_count > 1

    @classmethod
    def from_single(cls, episode: Episode) -> "DeduplicatedEpisode":
        """Wrap a single non-duplicate episode."""
        return cls(
            representative=episode,
            occurrence_count=1,
            first_occurrence=episode.start_time,
            last_occurrence=episode.end_time,
        )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_models.py::TestDeduplicatedEpisode -v`
Expected: PASS (4 tests)

**Step 5: Commit**

```bash
git add src/log_monitor/models.py tests/unit/test_models.py
git commit -m "feat(models): add DeduplicatedEpisode dataclass"
```

---

## Task 2: Add Deduplication Config

**Files:**
- Modify: `src/log_monitor/config.py`
- Test: `tests/unit/test_config.py`

**Step 1: Write the failing test**

Add to `tests/unit/test_config.py`:

```python
class TestDeduplicationConfig:
    """Test deduplication configuration."""

    def test_default_values(self) -> None:
        """Deduplication has sensible defaults."""
        config = DeduplicationConfig()

        assert config.enabled is True
        assert config.min_occurrences == 2

    def test_custom_values(self) -> None:
        """Can customize deduplication settings."""
        config = DeduplicationConfig(enabled=False, min_occurrences=5)

        assert config.enabled is False
        assert config.min_occurrences == 5
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestDeduplicationConfig -v`
Expected: FAIL with "cannot import name 'DeduplicationConfig'"

**Step 3: Write minimal implementation**

Add to `src/log_monitor/config.py` after other config dataclasses:

```python
@dataclass
class DeduplicationConfig:
    """Configuration for episode deduplication."""

    enabled: bool = True
    min_occurrences: int = 2
```

Update `ProcessingConfig` to include deduplication:

```python
@dataclass
class ProcessingConfig:
    """Processing pipeline configuration."""

    episode: EpisodeConfig = field(default_factory=EpisodeConfig)
    chunking: ChunkingConfig = field(default_factory=ChunkingConfig)
    deduplication: DeduplicationConfig = field(default_factory=DeduplicationConfig)
```

Update `_load_processing_config()` to parse deduplication section:

```python
def _load_processing_config(data: dict) -> ProcessingConfig:
    """Load processing configuration."""
    processing_data = data.get("processing", {})

    episode_data = processing_data.get("episode", {})
    episode = EpisodeConfig(
        time_gap_minutes=episode_data.get("time_gap_minutes", 5),
        max_events_per_episode=episode_data.get("max_events_per_episode", 100),
    )

    chunking_data = processing_data.get("chunking", {})
    chunking = ChunkingConfig(
        max_tokens_per_chunk=chunking_data.get("max_tokens_per_chunk", 6000),
        overlap_events=chunking_data.get("overlap_events", 0),
    )

    dedup_data = processing_data.get("deduplication", {})
    deduplication = DeduplicationConfig(
        enabled=dedup_data.get("enabled", True),
        min_occurrences=dedup_data.get("min_occurrences", 2),
    )

    return ProcessingConfig(
        episode=episode,
        chunking=chunking,
        deduplication=deduplication,
    )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestDeduplicationConfig -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat(config): add deduplication configuration"
```

---

## Task 3: Create EpisodeDeduplicator

**Files:**
- Create: `src/log_monitor/processing/deduplicator.py`
- Modify: `src/log_monitor/processing/__init__.py`
- Test: `tests/unit/test_deduplicator.py`

**Step 1: Write the failing tests**

Create `tests/unit/test_deduplicator.py`:

```python
"""Tests for episode deduplication."""

from datetime import UTC, datetime, timedelta

import pytest

from log_monitor.config import DeduplicationConfig
from log_monitor.models import DeduplicatedEpisode, Episode, LogEvent
from log_monitor.processing.deduplicator import EpisodeDeduplicator


class TestEpisodeDeduplicator:
    """Test episode deduplication functionality."""

    @pytest.fixture
    def config(self) -> DeduplicationConfig:
        """Create deduplication config for testing."""
        return DeduplicationConfig(enabled=True, min_occurrences=2)

    @pytest.fixture
    def make_episode(self):
        """Factory for creating test episodes."""

        def _make(
            minutes_offset: int = 0,
            container: str = "app",
            message: str = "test error",
            level: str = "ERROR",
        ) -> Episode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            start = base + timedelta(minutes=minutes_offset)
            end = start + timedelta(seconds=30)
            event = LogEvent(
                timestamp=start,
                container=container,
                level=level,
                message=message,
                raw_lines=["test"],
            )
            return Episode(
                events=[event],
                start_time=start,
                end_time=end,
                container=container,
            )

        return _make

    def test_groups_identical_episodes(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Episodes with same container and message are grouped."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Connection failed"),
            make_episode(5, message="Connection failed"),
            make_episode(10, message="Connection failed"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 1
        assert result[0].occurrence_count == 3
        assert result[0].representative.events[0].message == "Connection failed"

    def test_keeps_different_episodes_separate(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Episodes with different messages stay separate."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Error A"),
            make_episode(5, message="Error B"),
            make_episode(10, message="Error C"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 3
        assert all(d.occurrence_count == 1 for d in result)

    def test_groups_by_container(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Same message in different containers stays separate."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, container="nginx", message="Error"),
            make_episode(5, container="postgres", message="Error"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 2

    def test_tracks_time_range(
        self, config: DeduplicationConfig, make_episode
    ) -> None:
        """Grouped episodes track first and last occurrence."""
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Error"),
            make_episode(30, message="Error"),
            make_episode(60, message="Error"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert result[0].first_occurrence == episodes[0].start_time
        assert result[0].last_occurrence == episodes[2].end_time

    def test_disabled_returns_wrapped_episodes(self, make_episode) -> None:
        """When disabled, returns episodes wrapped as DeduplicatedEpisode."""
        config = DeduplicationConfig(enabled=False)
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Error"),
            make_episode(5, message="Error"),
        ]

        result = deduplicator.deduplicate(episodes)

        assert len(result) == 2
        assert all(d.occurrence_count == 1 for d in result)

    def test_respects_min_occurrences(self, make_episode) -> None:
        """Only groups episodes meeting min_occurrences threshold."""
        config = DeduplicationConfig(enabled=True, min_occurrences=3)
        deduplicator = EpisodeDeduplicator(config)

        episodes = [
            make_episode(0, message="Rare error"),
            make_episode(5, message="Rare error"),  # Only 2 occurrences
            make_episode(10, message="Common error"),
            make_episode(15, message="Common error"),
            make_episode(20, message="Common error"),  # 3 occurrences
        ]

        result = deduplicator.deduplicate(episodes)

        # "Rare error" appears twice but min is 3, so stays separate
        # "Common error" appears 3 times, gets grouped
        assert len(result) == 3  # 2 rare + 1 grouped common
        rare = [d for d in result if d.representative.events[0].message == "Rare error"]
        common = [d for d in result if d.representative.events[0].message == "Common error"]
        assert len(rare) == 2
        assert all(d.occurrence_count == 1 for d in rare)
        assert len(common) == 1
        assert common[0].occurrence_count == 3

    def test_empty_input(self, config: DeduplicationConfig) -> None:
        """Empty input returns empty list."""
        deduplicator = EpisodeDeduplicator(config)

        result = deduplicator.deduplicate([])

        assert result == []

    def test_signature_uses_first_event_message(
        self, config: DeduplicationConfig
    ) -> None:
        """Signature is based on first event message only."""
        base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)

        # Episode with multiple events - signature uses first event
        events1 = [
            LogEvent(
                timestamp=base,
                container="app",
                level="ERROR",
                message="Primary error",
                raw_lines=["test"],
            ),
            LogEvent(
                timestamp=base + timedelta(seconds=1),
                container="app",
                level="INFO",
                message="Context info",
                raw_lines=["test"],
            ),
        ]
        ep1 = Episode(
            events=events1,
            start_time=base,
            end_time=base + timedelta(seconds=1),
            container="app",
        )

        events2 = [
            LogEvent(
                timestamp=base + timedelta(minutes=5),
                container="app",
                level="ERROR",
                message="Primary error",
                raw_lines=["test"],
            ),
            LogEvent(
                timestamp=base + timedelta(minutes=5, seconds=1),
                container="app",
                level="INFO",
                message="Different context",
                raw_lines=["test"],
            ),
        ]
        ep2 = Episode(
            events=events2,
            start_time=base + timedelta(minutes=5),
            end_time=base + timedelta(minutes=5, seconds=1),
            container="app",
        )

        deduplicator = EpisodeDeduplicator(config)
        result = deduplicator.deduplicate([ep1, ep2])

        # Should be grouped because first event message matches
        assert len(result) == 1
        assert result[0].occurrence_count == 2
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_deduplicator.py -v`
Expected: FAIL with "No module named 'log_monitor.processing.deduplicator'"

**Step 3: Write minimal implementation**

Create `src/log_monitor/processing/deduplicator.py`:

```python
"""Episode deduplication - grouping repeated episodes."""

from log_monitor.config import DeduplicationConfig
from log_monitor.models import DeduplicatedEpisode, Episode


class EpisodeDeduplicator:
    """Groups duplicate episodes by signature.

    Signature is based on container + first event message.
    Grouped episodes are represented by one example with
    occurrence count and time range metadata.
    """

    def __init__(self, config: DeduplicationConfig) -> None:
        """Initialize deduplicator.

        Args:
            config: Deduplication configuration.
        """
        self.config = config

    def deduplicate(self, episodes: list[Episode]) -> list[DeduplicatedEpisode]:
        """Deduplicate episodes by signature.

        Args:
            episodes: List of episodes to deduplicate.

        Returns:
            List of deduplicated episodes.
        """
        if not episodes:
            return []

        if not self.config.enabled:
            return [DeduplicatedEpisode.from_single(ep) for ep in episodes]

        # Group episodes by signature
        groups: dict[str, list[Episode]] = {}
        for episode in episodes:
            sig = self._signature(episode)
            if sig not in groups:
                groups[sig] = []
            groups[sig].append(episode)

        # Convert groups to DeduplicatedEpisode
        result: list[DeduplicatedEpisode] = []
        for sig, group in groups.items():
            if len(group) >= self.config.min_occurrences:
                # Group meets threshold - create single deduplicated entry
                result.append(self._create_grouped(group))
            else:
                # Below threshold - keep as individual episodes
                for ep in group:
                    result.append(DeduplicatedEpisode.from_single(ep))

        # Sort by first occurrence time
        result.sort(key=lambda d: d.first_occurrence)
        return result

    def _signature(self, episode: Episode) -> str:
        """Generate signature for episode grouping.

        Signature is container + first event message.
        """
        first_message = episode.events[0].message if episode.events else ""
        return f"{episode.container}:{first_message}"

    def _create_grouped(self, episodes: list[Episode]) -> DeduplicatedEpisode:
        """Create a grouped DeduplicatedEpisode from multiple episodes."""
        # Use first episode as representative
        representative = episodes[0]

        # Find time range across all episodes
        first_occurrence = min(ep.start_time for ep in episodes)
        last_occurrence = max(ep.end_time for ep in episodes)

        return DeduplicatedEpisode(
            representative=representative,
            occurrence_count=len(episodes),
            first_occurrence=first_occurrence,
            last_occurrence=last_occurrence,
        )
```

Update `src/log_monitor/processing/__init__.py` to export the new class:

```python
"""Log processing pipeline components."""

from log_monitor.processing.chunker import Chunker
from log_monitor.processing.deduplicator import EpisodeDeduplicator
from log_monitor.processing.episode import EpisodeBuilder
from log_monitor.processing.filters import LogFilter
from log_monitor.processing.parser import LogParser

__all__ = [
    "Chunker",
    "EpisodeBuilder",
    "EpisodeDeduplicator",
    "LogFilter",
    "LogParser",
]
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_deduplicator.py -v`
Expected: PASS (9 tests)

**Step 5: Commit**

```bash
git add src/log_monitor/processing/deduplicator.py src/log_monitor/processing/__init__.py tests/unit/test_deduplicator.py
git commit -m "feat(processing): add EpisodeDeduplicator"
```

---

## Task 4: Update Chunker to Handle DeduplicatedEpisode

**Files:**
- Modify: `src/log_monitor/processing/chunker.py`
- Modify: `src/log_monitor/models.py` (update Chunk model)
- Modify: `tests/unit/test_chunker.py`

**Step 1: Write the failing test**

Add to `tests/unit/test_chunker.py`:

```python
from log_monitor.models import DeduplicatedEpisode


class TestChunkerWithDeduplicatedEpisodes:
    """Test chunking with deduplicated episodes."""

    @pytest.fixture
    def config(self) -> ChunkingConfig:
        """Create chunking config for testing."""
        return ChunkingConfig(max_tokens_per_chunk=1000, overlap_events=0)

    @pytest.fixture
    def make_deduped(self):
        """Factory for creating deduplicated episodes."""

        def _make(
            event_count: int = 5,
            container: str = "app",
            occurrence_count: int = 1,
        ) -> DeduplicatedEpisode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            events = []
            for i in range(event_count):
                events.append(
                    LogEvent(
                        timestamp=base + timedelta(seconds=i),
                        container=container,
                        level="ERROR",
                        message="x" * 50,
                        raw_lines=["test"],
                    )
                )
            episode = Episode(
                events=events,
                start_time=events[0].timestamp,
                end_time=events[-1].timestamp,
                container=container,
            )
            return DeduplicatedEpisode(
                representative=episode,
                occurrence_count=occurrence_count,
                first_occurrence=episode.start_time,
                last_occurrence=episode.end_time + timedelta(hours=occurrence_count),
            )

        return _make

    def test_chunks_deduplicated_episodes(
        self, config: ChunkingConfig, make_deduped
    ) -> None:
        """Chunker works with DeduplicatedEpisode input."""
        chunker = Chunker(config)
        episodes = [make_deduped(occurrence_count=5), make_deduped(occurrence_count=1)]

        chunks = chunker.chunk_deduplicated(episodes)

        assert len(chunks) >= 1
        assert all(hasattr(c, 'deduplicated_episodes') for c in chunks)

    def test_chunk_tracks_total_occurrences(
        self, config: ChunkingConfig, make_deduped
    ) -> None:
        """Chunk tracks total occurrence count."""
        chunker = Chunker(config)
        episodes = [make_deduped(occurrence_count=5), make_deduped(occurrence_count=3)]

        chunks = chunker.chunk_deduplicated(episodes)

        total_occurrences = sum(c.total_occurrences for c in chunks)
        assert total_occurrences == 8
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_chunker.py::TestChunkerWithDeduplicatedEpisodes -v`
Expected: FAIL with "Chunker has no attribute 'chunk_deduplicated'"

**Step 3: Write minimal implementation**

First, update `src/log_monitor/models.py` - modify the `Chunk` class to support deduplicated episodes:

```python
@dataclass
class Chunk:
    """A token-safe group of episodes for LLM processing."""

    episodes: list[Episode] = field(default_factory=list)
    deduplicated_episodes: list["DeduplicatedEpisode"] = field(default_factory=list)
    estimated_tokens: int = 0

    @property
    def total_events(self) -> int:
        """Total events across all episodes."""
        if self.deduplicated_episodes:
            return sum(ep.representative.event_count for ep in self.deduplicated_episodes)
        return sum(ep.event_count for ep in self.episodes)

    @property
    def total_occurrences(self) -> int:
        """Total occurrence count (for deduplicated chunks)."""
        if self.deduplicated_episodes:
            return sum(ep.occurrence_count for ep in self.deduplicated_episodes)
        return len(self.episodes)
```

Then update `src/log_monitor/processing/chunker.py`:

```python
"""Token-safe chunking of episodes."""

import tiktoken

from log_monitor.config import ChunkingConfig
from log_monitor.models import Chunk, DeduplicatedEpisode, Episode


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
            would_exceed = current_tokens + episode_tokens > self.config.max_tokens_per_chunk

            if would_exceed and current_episodes:
                # Save current chunk and start new one
                chunks.append(
                    Chunk(
                        episodes=current_episodes,
                        estimated_tokens=current_tokens,
                    )
                )
                current_episodes = []
                current_tokens = 0

            current_episodes.append(episode)
            current_tokens += episode_tokens

        # Don't forget the last chunk
        if current_episodes:
            chunks.append(
                Chunk(
                    episodes=current_episodes,
                    estimated_tokens=current_tokens,
                )
            )

        return chunks

    def chunk_deduplicated(
        self, episodes: list[DeduplicatedEpisode]
    ) -> list[Chunk]:
        """Chunk deduplicated episodes into token-safe groups.

        Args:
            episodes: List of deduplicated episodes to chunk.

        Returns:
            List of chunks with deduplicated_episodes populated.
        """
        if not episodes:
            return []

        chunks: list[Chunk] = []
        current_episodes: list[DeduplicatedEpisode] = []
        current_tokens = 0

        for episode in episodes:
            episode_tokens = self._estimate_tokens_deduplicated(episode)

            # Check if adding this episode would exceed limit
            would_exceed = current_tokens + episode_tokens > self.config.max_tokens_per_chunk

            if would_exceed and current_episodes:
                # Save current chunk and start new one
                chunks.append(
                    Chunk(
                        deduplicated_episodes=current_episodes,
                        estimated_tokens=current_tokens,
                    )
                )
                current_episodes = []
                current_tokens = 0

            current_episodes.append(episode)
            current_tokens += episode_tokens

        # Don't forget the last chunk
        if current_episodes:
            chunks.append(
                Chunk(
                    deduplicated_episodes=current_episodes,
                    estimated_tokens=current_tokens,
                )
            )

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

    def _estimate_tokens_deduplicated(self, episode: DeduplicatedEpisode) -> int:
        """Estimate token count for a deduplicated episode."""
        # Same as regular episode - we only send the representative
        return self._estimate_tokens(episode.representative)
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_chunker.py -v`
Expected: PASS (all tests including new ones)

**Step 5: Commit**

```bash
git add src/log_monitor/models.py src/log_monitor/processing/chunker.py tests/unit/test_chunker.py
git commit -m "feat(chunker): support deduplicated episodes"
```

---

## Task 5: Update LLM Client to Format Deduplicated Episodes

**Files:**
- Modify: `src/log_monitor/llm/openai.py`
- Modify: `tests/unit/test_openai_client.py`

**Step 1: Write the failing test**

Add to `tests/unit/test_openai_client.py`:

```python
class TestFormatDeduplicatedChunk:
    """Test formatting of deduplicated episodes."""

    @pytest.fixture
    def client(self, mock_openai) -> OpenAIClient:
        """Create client for testing."""
        config = LLMConfig(
            provider="openai",
            api_key="test-key",
            model="gpt-4o-mini",
        )
        return OpenAIClient(config)

    @pytest.fixture
    def make_deduped(self):
        """Factory for creating deduplicated episodes."""
        from log_monitor.models import DeduplicatedEpisode

        def _make(
            message: str = "Test error",
            container: str = "app",
            occurrence_count: int = 1,
            minutes_offset: int = 0,
        ) -> DeduplicatedEpisode:
            base = datetime(2025, 11, 29, 10, 0, 0, tzinfo=UTC)
            start = base + timedelta(minutes=minutes_offset)
            event = LogEvent(
                timestamp=start,
                container=container,
                level="ERROR",
                message=message,
                raw_lines=["test"],
            )
            episode = Episode(
                events=[event],
                start_time=start,
                end_time=start + timedelta(seconds=30),
                container=container,
            )
            return DeduplicatedEpisode(
                representative=episode,
                occurrence_count=occurrence_count,
                first_occurrence=start,
                last_occurrence=start + timedelta(hours=occurrence_count),
            )

        return _make

    def test_format_single_occurrence(self, client: OpenAIClient, make_deduped) -> None:
        """Single occurrence formats without occurrence metadata."""
        chunk = Chunk(deduplicated_episodes=[make_deduped(occurrence_count=1)])

        formatted = client._format_chunk(chunk)

        assert "--- Episode (app) ---" in formatted
        assert "Occurred" not in formatted

    def test_format_multiple_occurrences(self, client: OpenAIClient, make_deduped) -> None:
        """Multiple occurrences include count and time range."""
        chunk = Chunk(deduplicated_episodes=[make_deduped(occurrence_count=5)])

        formatted = client._format_chunk(chunk)

        assert "Occurred 5 times" in formatted
        assert "10:00:00" in formatted  # first occurrence time

    def test_format_mixed_occurrences(self, client: OpenAIClient, make_deduped) -> None:
        """Mix of single and multiple occurrences formats correctly."""
        chunk = Chunk(
            deduplicated_episodes=[
                make_deduped(message="Single error", occurrence_count=1),
                make_deduped(message="Repeated error", occurrence_count=10, minutes_offset=30),
            ]
        )

        formatted = client._format_chunk(chunk)

        assert "--- Episode (app) ---" in formatted
        assert "Occurred 10 times" in formatted
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_openai_client.py::TestFormatDeduplicatedChunk -v`
Expected: FAIL (formatting doesn't handle deduplicated episodes yet)

**Step 3: Write minimal implementation**

Update `src/log_monitor/llm/openai.py` - modify `_format_chunk` method:

```python
def _format_chunk(self, chunk: Chunk) -> str:
    """Format chunk for LLM prompt."""
    lines = []

    # Handle deduplicated episodes if present
    if chunk.deduplicated_episodes:
        for deduped in chunk.deduplicated_episodes:
            # Format header with occurrence info if duplicate
            if deduped.is_duplicate:
                first_time = deduped.first_occurrence.strftime("%H:%M:%S")
                last_time = deduped.last_occurrence.strftime("%H:%M:%S")
                lines.append(
                    f"--- Episode ({deduped.container}) "
                    f"[Occurred {deduped.occurrence_count} times: {first_time} - {last_time}] ---"
                )
            else:
                lines.append(f"--- Episode ({deduped.container}) ---")

            for event in deduped.events:
                lines.append(
                    f"[{event.timestamp.strftime('%H:%M:%S')}] "
                    f"[{event.level}] {event.message}"
                )
            lines.append("")
    else:
        # Original format for non-deduplicated episodes
        for episode in chunk.episodes:
            lines.append(f"--- Episode ({episode.container}) ---")
            for event in episode.events:
                lines.append(
                    f"[{event.timestamp.strftime('%H:%M:%S')}] "
                    f"[{event.level}] {event.message}"
                )
            lines.append("")

    return "\n".join(lines)
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_openai_client.py -v`
Expected: PASS (all tests)

**Step 5: Commit**

```bash
git add src/log_monitor/llm/openai.py tests/unit/test_openai_client.py
git commit -m "feat(llm): format deduplicated episodes with occurrence metadata"
```

---

## Task 6: Wire Up Deduplicator in CLI

**Files:**
- Modify: `src/log_monitor/cli.py`
- Modify: `tests/unit/test_cli.py`

**Step 1: Write the failing test**

Add to `tests/unit/test_cli.py`:

```python
class TestAnalyzeWithDeduplication:
    """Test analyze command with deduplication."""

    def test_dry_run_shows_deduplication_stats(
        self, runner: CliRunner, mock_docker, mock_config_files, tmp_path
    ) -> None:
        """Dry run output includes deduplication statistics."""
        # Create mock logs with duplicates
        mock_docker.return_value.containers.list.return_value = [
            MagicMock(name="app", attrs={"Name": "/app"})
        ]
        mock_docker.return_value.containers.get.return_value.logs.return_value = (
            b"2025-11-29T10:00:00.000Z ERROR Connection failed\n"
            b"2025-11-29T10:01:00.000Z ERROR Connection failed\n"
            b"2025-11-29T10:02:00.000Z ERROR Connection failed\n"
        )

        result = runner.invoke(
            cli,
            ["analyze", "--dry-run", "--config", str(tmp_path / "config.yaml")],
        )

        assert result.exit_code == 0
        assert "Unique episodes after deduplication" in result.output or "deduplicated" in result.output.lower()
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_cli.py::TestAnalyzeWithDeduplication -v`
Expected: FAIL (deduplication not wired up yet)

**Step 3: Write minimal implementation**

Update `src/log_monitor/cli.py`:

1. Add import at top:
```python
from log_monitor.processing import Chunker, EpisodeBuilder, EpisodeDeduplicator, LogFilter, LogParser
```

2. Update the `analyze` function to use deduplicator (after filtering, before chunking):

```python
# After line 162 (after filtering episodes):
# Deduplicate episodes
logger.info("Deduplicating episodes...")
deduplicator = EpisodeDeduplicator(config.processing.deduplication)
deduplicated_episodes = deduplicator.deduplicate(episodes)
unique_count = len(deduplicated_episodes)
total_occurrences = sum(d.occurrence_count for d in deduplicated_episodes)
logger.info(
    "Deduplicated to %d unique episodes (%d total occurrences)",
    unique_count,
    total_occurrences,
)

# Apply episode limit if specified (now on deduplicated episodes)
if episode_limit is not None and episode_limit > 0:
    deduplicated_episodes = deduplicated_episodes[:episode_limit]
    logger.info("Limited to %d episodes (--episode-limit)", episode_limit)

# Count events in deduplicated episodes for reporting
filtered_events = [e for ep in deduplicated_episodes for e in ep.events]
logger.info("Total events in deduplicated episodes: %d", len(filtered_events))

logger.info("Chunking episodes...")
chunks = chunker.chunk_deduplicated(deduplicated_episodes)
logger.info("Created %d chunks", len(chunks))
```

3. Update `_print_dry_run_output` function signature and body to show deduplication stats:

```python
def _print_dry_run_output(
    raw_logs: list[str],
    events: list,
    all_episodes: list,
    filtered_episodes: list,
    deduplicated_episodes: list,
    chunks: list,
    config,
    start_time,
    end_time,
) -> None:
    """Print dry-run output showing what would be sent to LLM."""
    from log_monitor.models import Chunk, DeduplicatedEpisode, Episode

    # Calculate totals
    total_tokens = sum(c.estimated_tokens for c in chunks)
    events_in_filtered = [e for ep in filtered_episodes for e in ep.events]
    events_in_deduped = [e for ep in deduplicated_episodes for e in ep.events]
    containers = list(set(e.container for e in events_in_filtered))
    total_occurrences = sum(d.occurrence_count for d in deduplicated_episodes)
    duplicate_count = sum(1 for d in deduplicated_episodes if d.is_duplicate)

    # Header
    click.echo("=" * 70)
    click.echo("DRY RUN - No LLM calls will be made")
    click.echo("=" * 70)
    click.echo()

    # Pipeline statistics
    click.echo("## Pipeline Statistics")
    click.echo(f"  Time window: {start_time.isoformat()} to {end_time.isoformat()}")
    click.echo(f"  Raw log lines: {len(raw_logs):,}")
    click.echo(f"  Parsed events: {len(events):,}")
    click.echo(f"  Episodes (all): {len(all_episodes):,}")
    click.echo(f"  Episodes with warnings/errors: {len(filtered_episodes):,} (kept {len(filtered_episodes)/len(all_episodes)*100:.1f}%)" if all_episodes else "  Episodes kept: 0")
    click.echo(f"  Events in kept episodes: {len(events_in_filtered):,} (includes context)")
    click.echo()

    # Deduplication statistics
    click.echo("## Deduplication Statistics")
    click.echo(f"  Unique episodes after deduplication: {len(deduplicated_episodes):,}")
    click.echo(f"  Episodes that were duplicates: {duplicate_count:,}")
    click.echo(f"  Total occurrences represented: {total_occurrences:,}")
    reduction = (1 - len(deduplicated_episodes) / len(filtered_episodes)) * 100 if filtered_episodes else 0
    click.echo(f"  Reduction: {reduction:.1f}%")
    click.echo()

    click.echo("## Chunking Statistics")
    click.echo(f"  Chunks created: {len(chunks):,}")
    click.echo(f"  Total estimated tokens: {total_tokens:,}")
    click.echo(f"  Containers: {', '.join(containers) or 'none'}")
    click.echo()

    # ... rest of the function stays similar but uses deduplicated_episodes
```

4. Update the call to `_print_dry_run_output` in analyze():

```python
if dry_run:
    _print_dry_run_output(
        raw_logs=raw_logs,
        events=events,
        all_episodes=all_episodes,
        filtered_episodes=episodes,
        deduplicated_episodes=deduplicated_episodes,
        chunks=chunks,
        config=config,
        start_time=start_time,
        end_time=end_time,
    )
    return
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_cli.py -v`
Expected: PASS

**Step 5: Run full test suite**

Run: `uv run pytest -v`
Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/log_monitor/cli.py tests/unit/test_cli.py
git commit -m "feat(cli): wire up episode deduplication in analyze command"
```

---

## Task 7: Update Documentation

**Files:**
- Modify: `CLAUDE.md`
- Modify: `config.yaml` (add example deduplication config)

**Step 1: Update CLAUDE.md**

Add to the Architecture section:

```markdown
### Deduplication
The `EpisodeDeduplicator` groups duplicate episodes (same container + first error message)
to reduce LLM API calls. Grouped episodes show occurrence count and time range.

Configuration in `config.yaml`:
```yaml
processing:
  deduplication:
    enabled: true       # Enable/disable deduplication
    min_occurrences: 2  # Minimum occurrences to group
```
```

**Step 2: Update config.yaml example**

Add deduplication section:

```yaml
processing:
  episode:
    time_gap_minutes: 5
    max_events_per_episode: 100
  chunking:
    max_tokens_per_chunk: 6000
  deduplication:
    enabled: true
    min_occurrences: 2
```

**Step 3: Commit**

```bash
git add CLAUDE.md config.yaml
git commit -m "docs: add deduplication documentation and config example"
```

---

## Task 8: Final Verification

**Step 1: Run full test suite**

```bash
uv run pytest -v
```
Expected: All tests PASS

**Step 2: Run dry run and compare**

```bash
uv run log-monitor analyze --start yesterday --dry-run
```

Compare against baseline:
- Baseline: 162 episodes → 52 chunks
- Expected: Significantly fewer chunks due to deduplication

**Step 3: Verify formatting**

Check that deduplicated episodes show:
- `[Occurred N times: HH:MM:SS - HH:MM:SS]` in episode header
- Single occurrence episodes show normal header

---

## Summary

| Task | Description | Files |
|------|-------------|-------|
| 1 | DeduplicatedEpisode model | models.py, test_models.py |
| 2 | Deduplication config | config.py, test_config.py |
| 3 | EpisodeDeduplicator | deduplicator.py, test_deduplicator.py |
| 4 | Chunker updates | chunker.py, models.py, test_chunker.py |
| 5 | LLM formatting | openai.py, test_openai_client.py |
| 6 | CLI integration | cli.py, test_cli.py |
| 7 | Documentation | CLAUDE.md, config.yaml |
| 8 | Final verification | - |
