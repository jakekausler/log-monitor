"""Unit tests for Docker log source (mocked)."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import DockerConfig, ContainersConfig
from log_monitor.sources.docker import DockerLogSource


class TestDockerLogSource:
    """Test DockerLogSource with mocked Docker client."""

    @pytest.fixture
    def docker_config(self) -> DockerConfig:
        """Create Docker config for testing."""
        return DockerConfig(
            containers=ContainersConfig(include=[], exclude=["watchtower"])
        )

    @pytest.fixture
    def mock_docker_client(self) -> MagicMock:
        """Create mock Docker client."""
        client = MagicMock()

        # Mock container
        container1 = MagicMock()
        container1.name = "nginx"
        container1.logs.return_value = b"2025-11-29T10:00:00.000000000Z INFO Request received\n2025-11-29T10:00:01.000000000Z INFO Request completed\n"

        container2 = MagicMock()
        container2.name = "watchtower"  # Should be excluded

        container3 = MagicMock()
        container3.name = "postgres"
        container3.logs.return_value = b"2025-11-29T10:00:00.000000000Z LOG database ready\n"

        client.containers.list.return_value = [container1, container2, container3]

        return client

    def test_fetch_logs_excludes_containers(
        self, docker_config: DockerConfig, mock_docker_client: MagicMock
    ) -> None:
        """Excluded containers are not queried."""
        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(docker_config)
            start = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            end = datetime(2025, 11, 29, 11, 0, 0, tzinfo=timezone.utc)

            logs = source.fetch_logs(start, end)

        # Should have logs from nginx and postgres, not watchtower
        containers = {container for container, _ in logs}
        assert "nginx" in containers
        assert "postgres" in containers
        assert "watchtower" not in containers

    def test_fetch_logs_returns_tuples(
        self, docker_config: DockerConfig, mock_docker_client: MagicMock
    ) -> None:
        """Logs are returned as (container, line) tuples."""
        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(docker_config)
            start = datetime(2025, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
            end = datetime(2025, 11, 29, 11, 0, 0, tzinfo=timezone.utc)

            logs = source.fetch_logs(start, end)

        assert len(logs) > 0
        for container, line in logs:
            assert isinstance(container, str)
            assert isinstance(line, str)
            assert len(line) > 0

    def test_list_containers(
        self, docker_config: DockerConfig, mock_docker_client: MagicMock
    ) -> None:
        """Lists available containers respecting filters."""
        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(docker_config)
            containers = source.list_containers()

        assert "nginx" in containers
        assert "postgres" in containers
        assert "watchtower" not in containers

    def test_include_filter_limits_containers(
        self, mock_docker_client: MagicMock
    ) -> None:
        """Include filter limits which containers are queried."""
        config = DockerConfig(
            containers=ContainersConfig(include=["nginx"], exclude=[])
        )

        with patch("docker.from_env", return_value=mock_docker_client):
            source = DockerLogSource(config)
            containers = source.list_containers()

        assert containers == ["nginx"]
