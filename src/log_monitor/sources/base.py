"""Abstract base class for log sources."""

from abc import ABC, abstractmethod
from datetime import datetime


class LogSource(ABC):
    """Abstract interface for log sources.

    Implementations fetch raw log lines from various backends
    (Docker, journald, Loki, etc.) for a given time window.
    """

    @abstractmethod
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
            Each log_line includes timestamp from the source.
        """
        pass

    @abstractmethod
    def list_containers(self) -> list[str]:
        """List available containers/sources.

        Returns:
            List of container/source names.
        """
        pass
