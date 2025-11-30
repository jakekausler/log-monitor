"""Tests for JSON output module."""

import json
from datetime import datetime, UTC
from pathlib import Path

import pytest

from log_monitor.output.json import JsonWriter
from log_monitor.config import OutputConfig


class TestJsonWriter:
    """Tests for JsonWriter class."""

    @pytest.fixture
    def config(self, tmp_path):
        """Create output config."""
        return OutputConfig(
            directory=str(tmp_path),
            filename_format="{date}-summary.json",
        )

    @pytest.fixture
    def writer(self, config):
        """Create JsonWriter instance."""
        return JsonWriter(config)

    def test_write_creates_json_file(self, writer, tmp_path):
        """write() creates a valid JSON file."""
        content = {
            "summary": "Test summary",
            "top_incidents": [],
            "warnings": [],
            "notable_recoveries": [],
            "patterns": [],
            "investigation_suggestions": [],
        }
        start_time = datetime(2025, 11, 30, 0, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 23, 59, 59, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=["nginx", "postgres"],
            event_count=100,
        )

        assert path.exists()
        assert path.suffix == ".json"

        data = json.loads(path.read_text())
        assert data["report_date"] == "2025-11-30"
        assert data["summary"] == "Test summary"
        assert data["containers_monitored"] == ["nginx", "postgres"]
        assert data["total_events"] == 100

    def test_write_includes_time_window(self, writer, tmp_path):
        """Report includes time window information."""
        content = {"summary": "Test", "top_incidents": []}
        start_time = datetime(2025, 11, 30, 8, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 20, 0, 0, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=[],
            event_count=0,
        )

        data = json.loads(path.read_text())
        assert "time_window" in data
        assert data["time_window"]["start"] == "2025-11-30T08:00:00+00:00"
        assert data["time_window"]["end"] == "2025-11-30T20:00:00+00:00"

    def test_write_includes_incidents_with_sources(self, writer, tmp_path):
        """Incidents include container/source information."""
        content = {
            "summary": "Database issues detected",
            "top_incidents": [
                {"type": "error", "message": "Connection refused", "container": "postgres", "severity": "critical"},
                {"type": "error", "message": "OOM killed", "container": "redis", "severity": "high"},
            ],
            "warnings": [],
            "notable_recoveries": [],
            "patterns": [],
            "investigation_suggestions": [],
        }
        start_time = datetime(2025, 11, 30, 0, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 23, 59, 59, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=["postgres", "redis"],
            event_count=50,
        )

        data = json.loads(path.read_text())
        assert len(data["top_incidents"]) == 2
        assert data["top_incidents"][0]["container"] == "postgres"
        assert data["top_incidents"][1]["container"] == "redis"

    def test_write_includes_generated_timestamp(self, writer, tmp_path):
        """Report includes generation timestamp."""
        content = {"summary": "Test"}
        start_time = datetime(2025, 11, 30, 0, 0, 0, tzinfo=UTC)
        end_time = datetime(2025, 11, 30, 23, 59, 59, tzinfo=UTC)

        path = writer.write(
            content=content,
            date="2025-11-30",
            start_time=start_time,
            end_time=end_time,
            containers=[],
            event_count=0,
        )

        data = json.loads(path.read_text())
        assert "generated_at" in data
