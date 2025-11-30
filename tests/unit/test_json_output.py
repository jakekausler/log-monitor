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
