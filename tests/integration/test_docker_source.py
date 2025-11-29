"""Integration tests for Docker log source.

These tests require Docker to be running and accessible.
Skip if Docker is not available.
"""

from datetime import datetime, timezone, timedelta

import pytest

try:
    import docker
    DOCKER_AVAILABLE = True
    try:
        docker.from_env().ping()
    except Exception:
        DOCKER_AVAILABLE = False
except ImportError:
    DOCKER_AVAILABLE = False

from log_monitor.config import DockerConfig, ContainersConfig
from log_monitor.sources.docker import DockerLogSource


@pytest.mark.skipif(not DOCKER_AVAILABLE, reason="Docker not available")
class TestDockerLogSourceIntegration:
    """Integration tests requiring Docker daemon."""

    @pytest.fixture
    def docker_config(self) -> DockerConfig:
        """Create Docker config for testing."""
        return DockerConfig(containers=ContainersConfig(include=[], exclude=[]))

    def test_list_containers_returns_running(
        self, docker_config: DockerConfig
    ) -> None:
        """Lists currently running containers."""
        source = DockerLogSource(docker_config)
        containers = source.list_containers()

        # Should be a list (may be empty if no containers running)
        assert isinstance(containers, list)

    def test_fetch_logs_returns_list(self, docker_config: DockerConfig) -> None:
        """Fetches logs and returns list of tuples."""
        source = DockerLogSource(docker_config)

        # Fetch logs for last hour
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=1)

        logs = source.fetch_logs(start, end)

        assert isinstance(logs, list)
        for item in logs:
            assert isinstance(item, tuple)
            assert len(item) == 2
            container, line = item
            assert isinstance(container, str)
            assert isinstance(line, str)
