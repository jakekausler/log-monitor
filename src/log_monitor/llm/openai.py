"""OpenAI LLM client implementation."""

import json
import logging

import openai

from log_monitor.config import LLMConfig
from log_monitor.llm.base import LLMClient
from log_monitor.models import Chunk, ChunkSummary

logger = logging.getLogger(__name__)


CHUNK_SYSTEM_PROMPT = """You are a senior SRE analyzing homelab logs. Your task is to summarize a chunk of log events.

Analyze the logs and provide:
1. A brief summary (2-3 sentences) of what happened
2. Any incidents (errors, failures, crashes)
3. Any warnings or degradations
4. Notable successes (recoveries, successful operations)

Focus on:
- Root causes, not just symptoms
- Patterns and correlations
- Actionable insights

IMPORTANT: Every incident, warning, and success MUST include the 'container' field with the exact source name from the logs. This is required for traceability.

Respond with valid JSON in this exact format:
{
    "summary": "Brief overview of events",
    "incidents": [{"type": "error|failure|crash", "message": "description", "container": "source_name"}],
    "warnings": [{"type": "warning|degradation", "message": "description", "container": "source_name"}],
    "notable_successes": [{"type": "recovery|success", "message": "description", "container": "source_name"}]
}"""

DAILY_SYSTEM_PROMPT = """You are a senior SRE creating a daily intelligence report for a homelab.

Based on the chunk summaries provided, create a comprehensive daily report in Markdown format.

Include these sections:
- 🔴 **Top Incidents**: Critical errors requiring attention
- ⚠️ **Warnings & Degradations**: Issues to monitor
- ✅ **Notable Recoveries**: Systems that recovered from issues
- 📈 **Patterns & Trends**: Recurring themes or correlations
- 🧠 **Investigation Suggestions**: What to look into
- 🟢 **Overall System Health**: Brief assessment

IMPORTANT: Always prefix each finding with its source in brackets, e.g., "[nginx] Connection refused". This links issues to their source container/service.

Be concise and actionable. Focus on what needs attention."""

DAILY_JSON_SYSTEM_PROMPT = """You are a senior SRE creating a daily intelligence report for a homelab.

Based on the chunk summaries provided, create a comprehensive daily report.

IMPORTANT: Every incident, warning, and recovery MUST include the 'container' field with the exact source name.

Respond with valid JSON in this exact format:
{
    "summary": "Overall system health assessment (2-3 sentences)",
    "top_incidents": [
        {"type": "error|failure|crash", "message": "description", "container": "source_name", "severity": "critical|high|medium|low"}
    ],
    "warnings": [
        {"type": "warning|degradation", "message": "description", "container": "source_name"}
    ],
    "notable_recoveries": [
        {"type": "recovery|success", "message": "description", "container": "source_name"}
    ],
    "patterns": ["Pattern 1", "Pattern 2"],
    "investigation_suggestions": ["Suggestion 1", "Suggestion 2"]
}

Be concise and actionable. Focus on what needs attention."""


class OpenAIClient(LLMClient):
    """OpenAI API client for log summarization."""

    def __init__(self, config: LLMConfig) -> None:
        """Initialize OpenAI client.

        Args:
            config: LLM configuration with API key.
        """
        self.config = config
        self._client = openai.OpenAI(api_key=config.api_key)

    def summarize_chunk(self, chunk: Chunk) -> ChunkSummary:
        """Generate summary for a single chunk.

        Args:
            chunk: Chunk of episodes to summarize.

        Returns:
            Structured summary of the chunk.
        """
        formatted_logs = self._format_chunk(chunk)

        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=[
                {"role": "system", "content": CHUNK_SYSTEM_PROMPT},
                {"role": "user", "content": f"Analyze these logs:\n\n{formatted_logs}"},
            ],
            temperature=self.config.temperature,
            max_tokens=self.config.max_chunk_summary_tokens,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        if content is None:
            content = "{}"

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            logger.warning("Failed to parse LLM response as JSON: %s", content)
            data = {
                "summary": content,
                "incidents": [],
                "warnings": [],
                "notable_successes": [],
            }

        return ChunkSummary(
            summary=data.get("summary", ""),
            incidents=data.get("incidents", []),
            warnings=data.get("warnings", []),
            notable_successes=data.get("notable_successes", []),
        )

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
        formatted_summaries = self._format_chunk_summaries(chunk_summaries)

        if output_format == "json":
            system_prompt = DAILY_JSON_SYSTEM_PROMPT
            response_format = {"type": "json_object"}
        else:
            system_prompt = DAILY_SYSTEM_PROMPT
            response_format = None

        create_kwargs = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": f"Create a daily report for {date}:\n\n{formatted_summaries}",
                },
            ],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_daily_summary_tokens,
        }

        if response_format:
            create_kwargs["response_format"] = response_format

        response = self._client.chat.completions.create(**create_kwargs)

        content = response.choices[0].message.content
        if content is None:
            content = "{}" if output_format == "json" else ""

        if output_format == "json":
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                logger.warning("Failed to parse JSON daily summary: %s", content)
                return {
                    "summary": content,
                    "top_incidents": [],
                    "warnings": [],
                    "notable_recoveries": [],
                    "patterns": [],
                    "investigation_suggestions": [],
                }

        return content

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
                        f"[{event.timestamp.strftime('%H:%M:%S')}] " f"[{event.level}] {event.message}"
                    )
                lines.append("")

        return "\n".join(lines)

    def _format_chunk_summaries(self, summaries: list[ChunkSummary]) -> str:
        """Format chunk summaries for daily summary prompt."""
        lines = []
        for i, summary in enumerate(summaries, 1):
            lines.append(f"## Chunk {i}")
            lines.append(f"**Summary:** {summary.summary}")

            if summary.incidents:
                lines.append("**Incidents:**")
                for inc in summary.incidents:
                    lines.append(f"  - {inc.get('message', str(inc))}")

            if summary.warnings:
                lines.append("**Warnings:**")
                for warn in summary.warnings:
                    lines.append(f"  - {warn.get('message', str(warn))}")

            if summary.notable_successes:
                lines.append("**Successes:**")
                for success in summary.notable_successes:
                    lines.append(f"  - {success.get('message', str(success))}")

            lines.append("")

        return "\n".join(lines)
