"""Log source adapters."""

from log_monitor.sources.base import LogSource
from log_monitor.sources.docker import DockerLogSource

__all__ = ["LogSource", "DockerLogSource"]
