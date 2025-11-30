"""JSON report output."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from log_monitor.config import OutputConfig


class JsonWriter:
    """Writes summary reports as JSON files."""

    def __init__(self, config: OutputConfig) -> None:
        """Initialize JSON writer.

        Args:
            config: Output configuration.
        """
        self.config = config

    def write(
        self,
        content: dict[str, Any],
        date: str,
        start_time: datetime,
        end_time: datetime,
        containers: list[str],
        event_count: int,
    ) -> Path:
        """Write summary to JSON file.

        Args:
            content: LLM-generated summary content as dict.
            date: Date being summarized (YYYY-MM-DD).
            start_time: Start of time window.
            end_time: End of time window.
            containers: List of monitored containers.
            event_count: Total events processed.

        Returns:
            Path to written file.
        """
        # Ensure output directory exists
        output_dir = Path(self.config.directory)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Generate filename (change extension to .json)
        base_filename = self.config.filename_format.format(date=date)
        if base_filename.endswith(".md"):
            base_filename = base_filename[:-3] + ".json"
        elif not base_filename.endswith(".json"):
            base_filename += ".json"
        output_path = output_dir / base_filename

        # Build report structure
        report = self._build_report(
            content=content,
            date=date,
            start_time=start_time,
            end_time=end_time,
            containers=containers,
            event_count=event_count,
        )

        # Write file
        output_path.write_text(json.dumps(report, indent=2, default=str))

        return output_path

    def _build_report(
        self,
        content: dict[str, Any],
        date: str,
        start_time: datetime,
        end_time: datetime,
        containers: list[str],
        event_count: int,
    ) -> dict[str, Any]:
        """Build complete report structure."""
        return {
            "report_date": date,
            "time_window": {
                "start": start_time.isoformat(),
                "end": end_time.isoformat(),
            },
            "containers_monitored": containers,
            "total_events": event_count,
            "generated_at": datetime.now(UTC).isoformat(),
            **content,
        }
