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
