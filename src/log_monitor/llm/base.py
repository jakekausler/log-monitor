"""Abstract base class for LLM clients."""

from abc import ABC, abstractmethod

from log_monitor.models import Chunk, ChunkSummary


class LLMClient(ABC):
    """Abstract interface for LLM providers.

    Implementations handle provider-specific API calls
    while maintaining consistent interface.
    """

    @abstractmethod
    def summarize_chunk(self, chunk: Chunk) -> ChunkSummary:
        """Generate summary for a single chunk.

        Args:
            chunk: Chunk of episodes to summarize.

        Returns:
            Structured summary of the chunk.
        """
        pass

    @abstractmethod
    def create_daily_summary(
        self,
        chunk_summaries: list[ChunkSummary],
        date: str,
        output_format: str = "markdown",
    ) -> str | dict:
        """Generate final daily summary from chunk summaries.

        Args:
            chunk_summaries: List of chunk summaries.
            date: Date being summarized (YYYY-MM-DD).
            output_format: "markdown" or "json".

        Returns:
            Markdown string or dict depending on output_format.
        """
        pass
