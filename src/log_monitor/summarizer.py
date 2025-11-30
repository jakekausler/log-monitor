"""Summarization orchestrator."""

import logging
from typing import Any

from log_monitor.llm.base import LLMClient
from log_monitor.models import Chunk, ChunkSummary

logger = logging.getLogger(__name__)


class Summarizer:
    """Orchestrates the multi-pass LLM summarization.

    1. Summarize each chunk independently
    2. Combine chunk summaries into daily summary
    """

    def __init__(self, llm_client: LLMClient) -> None:
        """Initialize summarizer.

        Args:
            llm_client: LLM client for generating summaries.
        """
        self.llm = llm_client

    def summarize(
        self,
        chunks: list[Chunk],
        date: str,
        output_format: str = "markdown",
    ) -> str | dict[str, Any]:
        """Generate daily summary from chunks.

        Args:
            chunks: List of chunks to summarize.
            date: Date being summarized (YYYY-MM-DD).
            output_format: "markdown" or "json".

        Returns:
            Markdown string or dict depending on output_format.
        """
        if not chunks:
            if output_format == "json":
                return {
                    "summary": "No log data available for this period.",
                    "top_incidents": [],
                    "warnings": [],
                    "notable_recoveries": [],
                    "patterns": [],
                    "investigation_suggestions": [],
                }
            return f"# Log Summary - {date}\n\nNo log data available for this period."

        # First pass: summarize each chunk
        chunk_summaries: list[ChunkSummary] = []
        for i, chunk in enumerate(chunks):
            logger.info(
                "Summarizing chunk %d/%d (%d events)",
                i + 1,
                len(chunks),
                chunk.total_events,
            )
            summary = self.llm.summarize_chunk(chunk)
            chunk_summaries.append(summary)

        # Second pass: create daily summary
        logger.info("Creating daily summary from %d chunk summaries", len(chunk_summaries))
        daily_summary = self.llm.create_daily_summary(
            chunk_summaries,
            date,
            output_format=output_format,
        )

        return daily_summary
