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
            return sum(len(ep.events) for ep in self.deduplicated_episodes)
        return sum(ep.event_count for ep in self.episodes)

    @property
    def total_occurrences(self) -> int:
        """Total occurrence count (for deduplicated chunks)."""
        if self.deduplicated_episodes:
            return sum(ep.occurrence_count for ep in self.deduplicated_episodes)
        return len(self.episodes)


@dataclass
class ChunkSummary:
    """LLM-generated summary of a chunk."""

    summary: str
    incidents: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    notable_successes: list[dict[str, Any]] = field(default_factory=list)
