"""Tests for log filtering."""

from datetime import UTC, datetime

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
                timestamp=datetime.now(UTC),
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

    def test_keyword_filters_unknown_level(self, make_event) -> None:
        """Keywords trigger importance for events with unknown log level."""
        config = FiltersConfig(
            min_level="WARN",
            exclude_patterns=[],
            importance_keywords=["error", "failed", "timeout"],
        )
        filter = LogFilter(config)

        events = [
            make_event("UNKNOWN", "connection timeout occurred"),
            make_event("UNKNOWN", "normal status message"),
            make_event("UNKNOWN", "operation failed unexpectedly"),
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 2
        messages = [e.message for e in filtered]
        assert "connection timeout occurred" in messages
        assert "operation failed unexpectedly" in messages
        assert "normal status message" not in messages

    def test_keyword_uses_word_boundary(self, make_event) -> None:
        """Keywords match whole words only, not substrings."""
        config = FiltersConfig(
            min_level="WARN",
            exclude_patterns=[],
            importance_keywords=["error"],
        )
        filter = LogFilter(config)

        events = [
            make_event("UNKNOWN", "an error occurred"),  # should match
            make_event("UNKNOWN", "errorhandler initialized"),  # should NOT match
            make_event("UNKNOWN", "myerror class loaded"),  # should NOT match
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 1
        assert filtered[0].message == "an error occurred"

    def test_keyword_case_insensitive(self, make_event) -> None:
        """Keywords match case-insensitively."""
        config = FiltersConfig(
            min_level="WARN",
            exclude_patterns=[],
            importance_keywords=["error", "failed"],
        )
        filter = LogFilter(config)

        events = [
            make_event("UNKNOWN", "ERROR in module"),
            make_event("UNKNOWN", "Error detected"),
            make_event("UNKNOWN", "FAILED to connect"),
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 3

    def test_known_level_ignores_keywords(self, make_event) -> None:
        """Events with known levels use level hierarchy, not keywords."""
        config = FiltersConfig(
            min_level="WARN",
            exclude_patterns=[],
            importance_keywords=["error", "failed"],
        )
        filter = LogFilter(config)

        events = [
            make_event("INFO", "operation failed"),  # known level, below min
            make_event("DEBUG", "error in debug"),  # known level, below min
            make_event("WARN", "normal warning"),  # known level, meets min
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 1
        assert filtered[0].message == "normal warning"

    def test_exclude_patterns_override_keywords(self, make_event) -> None:
        """Exclude patterns filter out events even if they match keywords."""
        config = FiltersConfig(
            min_level="WARN",
            exclude_patterns=["health.?check"],
            importance_keywords=["error", "failed"],
        )
        filter = LogFilter(config)

        events = [
            make_event("UNKNOWN", "healthcheck error"),  # matches keyword but excluded
            make_event("UNKNOWN", "connection failed"),  # matches keyword, not excluded
        ]

        filtered = filter.apply(events)

        assert len(filtered) == 1
        assert filtered[0].message == "connection failed"
