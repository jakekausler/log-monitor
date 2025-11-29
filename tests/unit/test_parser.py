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
