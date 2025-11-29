"""Pytest fixtures for log-monitor tests."""

from pathlib import Path

import pytest

from log_monitor.config import Config, load_config


@pytest.fixture
def sample_config(tmp_path: Path) -> Config:
    """Create a sample configuration for testing."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        """
docker:
  containers:
    include: []
    exclude: []
filters:
  min_level: INFO
  exclude_patterns: []
processing:
  episode:
    time_gap_minutes: 5
    max_events_per_episode: 100
  chunking:
    max_tokens_per_chunk: 6000
    overlap_events: 2
llm:
  provider: openai
  model: gpt-4o-mini
  temperature: 0.3
output:
  directory: ./summaries
"""
    )
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=sk-test-key-for-testing")

    return load_config(config_path=config_file, env_path=env_file)


@pytest.fixture
def sample_log_lines() -> list[str]:
    """Sample Docker log lines for testing."""
    return [
        "2025-11-29T10:00:00.000000000Z INFO Starting application",
        "2025-11-29T10:00:01.000000000Z DEBUG Loading configuration",
        "2025-11-29T10:00:02.000000000Z INFO Server listening on port 8080",
        "2025-11-29T10:00:05.000000000Z WARN High memory usage detected",
        "2025-11-29T10:00:10.000000000Z ERROR Connection failed",
        "  at connectToDatabase (db.js:42)",
        "  at init (server.js:15)",
        "2025-11-29T10:00:11.000000000Z INFO Retrying connection...",
        "2025-11-29T10:00:12.000000000Z INFO Connection established",
    ]
