"""Tests for log filtering."""

from datetime import datetime, timezone

import pytest

from log_monitor.config import FiltersConfig
from log_monitor.models import LogEvent
from log_monitor.processing.filters import LogFilter


class TestLogFilter:
    """Test log filtering functionality."""

    @pytest.fixture
    def make_event(self):
        """Factory for creating test events."""
        def _make(level: str, message: str, container: str = "app") -> LogEvent:
            return LogEvent(
                timestamp=datetime.now(timezone.utc),
                container=container,
                level=level,
                message=message,
                raw_lines=[f"2025-11-29T10:00:00Z {level} {message}"],
            )
        return _make

    def test_filter_by_min_level_info(self, make_event) -> None:
        """INFO min level filters out DEBUG."""
        config = FiltersConfig(min_level="INFO", exclude_patterns=[])
        filter = LogFilter(config)

        events = [
            make_event("DEBUG", "debug msg"),
            make_event("INFO", "info msg"),
            make_event("WARN", "warn msg"),
            make_event("ERROR", "error msg"),
        ]

        filtered = filter.apply(events)

        levels = [e.level for e in filtered]
        assert "DEBUG" not in levels
        assert "INFO" in levels
        assert "WARN" in levels
        assert "ERROR" in levels

    def test_filter_by_min_level_warn(self, make_event) -> None:
        """WARN min level filters out DEBUG and INFO."""
        config = FiltersConfig(min_level="WARN", exclude_patterns=[])
        filter = LogFilter(config)

        events = [
            make_event("DEBUG", "debug msg"),
            make_event("INFO", "info msg"),
            make_event("WARN", "warn msg"),
            make_event("ERROR", "error msg"),
        ]

        filtered = filter.apply(events)

        levels = [e.level for e in filtered]
        assert levels == ["WARN", "ERROR"]

    def test_filter_by_pattern(self, make_event) -> None:
        """Exclude patterns filter out matching messages."""
        config = FiltersConfig(
            min_level="DEBUG",
            exclude_patterns=["health.?check", "heartbeat"],
        )
        filter = LogFilter(config)

        events = [
            make_event("INFO", "healthcheck passed"),
            make_event("INFO", "health check ok"),
            make_event("DEBUG", "heartbeat received"),
            make_event("INFO", "actual log message"),
            make_event("ERROR", "connection failed"),
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 2
        messages = [e.message for e in filtered]
        assert "actual log message" in messages
        assert "connection failed" in messages

    def test_filter_empty_patterns(self, make_event) -> None:
        """No exclude patterns keeps all events (after level filter)."""
        config = FiltersConfig(min_level="INFO", exclude_patterns=[])
        filter = LogFilter(config)

        events = [
            make_event("INFO", "message 1"),
            make_event("INFO", "message 2"),
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 2

    def test_filter_empty_input(self) -> None:
        """Empty input returns empty output."""
        config = FiltersConfig(min_level="INFO", exclude_patterns=[])
        filter = LogFilter(config)

        filtered = filter.apply([])

        assert filtered == []
