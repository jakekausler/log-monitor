"""Docker log source implementation."""

from datetime import datetime

import docker
from docker.models.containers import Container

from log_monitor.config import DockerConfig
from log_monitor.sources.base import LogSource


class DockerLogSource(LogSource):
    """Fetches logs from local Docker containers."""

    def __init__(self, config: DockerConfig) -> None:
        """Initialize Docker log source.

        Args:
            config: Docker configuration with container filters.
        """
        self.config = config
        self._client = docker.from_env()

    def _should_include_container(self, container: Container) -> bool:
        """Check if container should be included based on config."""
        name = container.name

        # Check exclude list first
        if name in self.config.containers.exclude:
            return False

        # If include list is empty, include all (except excluded)
        if not self.config.containers.include:
            return True

        # Otherwise, only include if in include list
        return name in self.config.containers.include

    def _get_containers(self) -> list[Container]:
        """Get list of containers to query."""
        all_containers = self._client.containers.list()
        return [c for c in all_containers if self._should_include_container(c)]

    def fetch_logs(
        self,
        start_time: datetime,
        end_time: datetime,
    ) -> list[tuple[str, str]]:
        """Fetch raw log lines for the given time window.

        Args:
            start_time: Start of time window (inclusive).
            end_time: End of time window (inclusive).

        Returns:
            List of (container_name, log_line) tuples.
        """
        results: list[tuple[str, str]] = []
        containers = self._get_containers()

        for container in containers:
            container_name = container.name or "unknown"
            try:
                # Docker expects Unix timestamps
                logs_bytes = container.logs(
                    since=start_time,
                    until=end_time,
                    timestamps=True,
                    stream=False,
                )

                # Decode and split into lines
                if isinstance(logs_bytes, bytes):
                    logs_text = logs_bytes.decode("utf-8", errors="replace")
                else:
                    logs_text = logs_bytes

                for line in logs_text.splitlines():
                    if line.strip():
                        results.append((container_name, line))

            except Exception as e:
                # Log error but continue with other containers
                results.append((container_name, f"ERROR: Failed to fetch logs: {e}"))

        return results

    def list_containers(self) -> list[str]:
        """List available containers respecting filters.

        Returns:
            List of container names.
        """
        containers = self._get_containers()
        return [c.name or "unknown" for c in containers]
