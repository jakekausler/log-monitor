"""Configuration loading and validation."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

from log_monitor.config_resolver import resolve_env_vars


class ConfigError(Exception):
    """Configuration error."""

    pass


@dataclass
class ContainersConfig:
    """Docker container filter configuration."""

    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)


@dataclass
class DockerConfig:
    """Docker source configuration."""

    containers: ContainersConfig = field(default_factory=ContainersConfig)


@dataclass
class FileSourceEntry:
    """Configuration for a single file source."""

    name: str
    path: str  # glob pattern
    exclude: list[str] = field(default_factory=list)


@dataclass
class FilesConfig:
    """File source configuration."""

    enabled: bool = False
    sources: list[FileSourceEntry] = field(default_factory=list)


@dataclass
class JournaldConfig:
    """Journald source configuration."""

    enabled: bool = False
    units: list[str] = field(default_factory=list)  # systemd units to monitor
    priority: str = "warning"  # minimum priority


@dataclass
class SyslogSourceConfig:
    """Configuration for a syslog-based source."""

    enabled: bool = False


@dataclass
class SystemLogsConfig:
    """System logs configuration."""

    journald: JournaldConfig = field(default_factory=JournaldConfig)
    auth: SyslogSourceConfig = field(default_factory=SyslogSourceConfig)
    cron: SyslogSourceConfig = field(default_factory=SyslogSourceConfig)
    kernel: SyslogSourceConfig = field(default_factory=SyslogSourceConfig)


@dataclass
class FiltersConfig:
    """Log filtering configuration."""

    min_level: str = "INFO"
    exclude_patterns: list[str] = field(default_factory=list)
    # Keywords that indicate importance when log level is unknown
    importance_keywords: list[str] = field(default_factory=list)


@dataclass
class EpisodeConfig:
    """Episode grouping configuration."""

    time_gap_minutes: int = 5
    max_events_per_episode: int = 100


@dataclass
class ChunkingConfig:
    """Chunking configuration."""

    max_tokens_per_chunk: int = 6000
    overlap_events: int = 2


@dataclass
class DeduplicationConfig:
    """Configuration for episode deduplication."""

    enabled: bool = True
    min_occurrences: int = 2


@dataclass
class ProcessingConfig:
    """Processing configuration."""

    episode: EpisodeConfig = field(default_factory=EpisodeConfig)
    chunking: ChunkingConfig = field(default_factory=ChunkingConfig)
    deduplication: DeduplicationConfig = field(default_factory=DeduplicationConfig)


@dataclass
class LLMConfig:
    """LLM configuration."""

    provider: str = "openai"
    model: str = "gpt-4o-mini"
    temperature: float = 0.3
    max_chunk_summary_tokens: int = 500
    max_daily_summary_tokens: int = 2000
    api_key: str = ""


@dataclass
class OutputConfig:
    """Output configuration."""

    directory: str = "./summaries"
    filename_format: str = "{date}-homelab-summary.md"
    format: str = "markdown"  # "markdown" or "json"


@dataclass
class SmtpConfig:
    """SMTP server configuration."""

    host: str = "smtp.gmail.com"
    port: int = 587
    tls: str = "starttls"  # "starttls", "ssl", or "none"
    username: str = ""
    password: str = ""


@dataclass
class EmailConfig:
    """Email notification configuration."""

    enabled: bool = False
    smtp: SmtpConfig = field(default_factory=SmtpConfig)
    from_addr: str = ""
    to: list[str] = field(default_factory=list)
    subject_format: str = "Homelab Log Summary - {date}"


@dataclass
class Config:
    """Main configuration object."""

    docker: DockerConfig = field(default_factory=DockerConfig)
    files: FilesConfig = field(default_factory=FilesConfig)
    system_logs: SystemLogsConfig = field(default_factory=SystemLogsConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    email: EmailConfig = field(default_factory=EmailConfig)


VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARN", "WARNING", "ERROR"}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Deep merge two dictionaries."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _build_config(data: dict[str, Any], api_key: str) -> Config:
    """Build Config object from dictionary."""
    # Docker config
    docker_data = data.get("docker", {})
    containers_data = docker_data.get("containers", {})
    containers = ContainersConfig(
        include=containers_data.get("include", []),
        exclude=containers_data.get("exclude", []),
    )
    docker = DockerConfig(containers=containers)

    # Files config
    files_data = data.get("files", {})
    file_sources = []
    for source_data in files_data.get("sources", []):
        file_sources.append(FileSourceEntry(
            name=source_data.get("name", ""),
            path=source_data.get("path", ""),
            exclude=source_data.get("exclude", []),
        ))
    files = FilesConfig(
        enabled=files_data.get("enabled", False),
        sources=file_sources,
    )

    # System logs config
    syslog_data = data.get("system_logs", {})
    journald_data = syslog_data.get("journald", {})
    journald = JournaldConfig(
        enabled=journald_data.get("enabled", False),
        units=journald_data.get("units", []),
        priority=journald_data.get("priority", "warning"),
    )
    auth_data = syslog_data.get("auth", {})
    auth = SyslogSourceConfig(enabled=auth_data.get("enabled", False))
    cron_data = syslog_data.get("cron", {})
    cron = SyslogSourceConfig(enabled=cron_data.get("enabled", False))
    kernel_data = syslog_data.get("kernel", {})
    kernel = SyslogSourceConfig(enabled=kernel_data.get("enabled", False))
    system_logs = SystemLogsConfig(
        journald=journald,
        auth=auth,
        cron=cron,
        kernel=kernel,
    )

    # Filters config
    filters_data = data.get("filters", {})
    filters = FiltersConfig(
        min_level=filters_data.get("min_level", "INFO"),
        exclude_patterns=filters_data.get("exclude_patterns", []),
        importance_keywords=filters_data.get("importance_keywords", []),
    )

    # Processing config
    processing_data = data.get("processing", {})
    episode_data = processing_data.get("episode", {})
    episode = EpisodeConfig(
        time_gap_minutes=episode_data.get("time_gap_minutes", 5),
        max_events_per_episode=episode_data.get("max_events_per_episode", 100),
    )
    chunking_data = processing_data.get("chunking", {})
    chunking = ChunkingConfig(
        max_tokens_per_chunk=chunking_data.get("max_tokens_per_chunk", 6000),
        overlap_events=chunking_data.get("overlap_events", 2),
    )
    dedup_data = processing_data.get("deduplication", {})
    deduplication = DeduplicationConfig(
        enabled=dedup_data.get("enabled", True),
        min_occurrences=dedup_data.get("min_occurrences", 2),
    )
    processing = ProcessingConfig(episode=episode, chunking=chunking, deduplication=deduplication)

    # LLM config
    llm_data = data.get("llm", {})
    llm = LLMConfig(
        provider=llm_data.get("provider", "openai"),
        model=llm_data.get("model", "gpt-4o-mini"),
        temperature=llm_data.get("temperature", 0.3),
        max_chunk_summary_tokens=llm_data.get("max_chunk_summary_tokens", 500),
        max_daily_summary_tokens=llm_data.get("max_daily_summary_tokens", 2000),
        api_key=api_key,
    )

    # Output config
    output_data = data.get("output", {})
    output = OutputConfig(
        directory=output_data.get("directory", "./summaries"),
        filename_format=output_data.get("filename_format", "{date}-homelab-summary.md"),
        format=output_data.get("format", "markdown"),
    )

    # Email config
    email_data = data.get("email", {})
    smtp_data = email_data.get("smtp", {})
    smtp = SmtpConfig(
        host=smtp_data.get("host", "smtp.gmail.com"),
        port=smtp_data.get("port", 587),
        tls=smtp_data.get("tls", "starttls"),
        username=smtp_data.get("username", ""),
        password=smtp_data.get("password", ""),
    )
    email = EmailConfig(
        enabled=email_data.get("enabled", False),
        smtp=smtp,
        from_addr=email_data.get("from", ""),
        to=email_data.get("to", []),
        subject_format=email_data.get("subject_format", "Homelab Log Summary - {date}"),
    )

    return Config(
        docker=docker,
        files=files,
        system_logs=system_logs,
        filters=filters,
        processing=processing,
        llm=llm,
        output=output,
        email=email,
    )


def load_config(
    config_path: Path | None = None,
    env_path: Path | None = None,
) -> Config:
    """Load configuration from YAML and environment files.

    Args:
        config_path: Path to config.yaml. Defaults to ./config.yaml.
        env_path: Path to .env file. Defaults to ./.env.

    Returns:
        Validated Config object.

    Raises:
        ConfigError: If configuration is invalid.
    """
    import logging
    logger = logging.getLogger(__name__)

    # Determine paths
    if config_path is None:
        config_path = Path("config.yaml")
    if env_path is None:
        env_path = Path(".env")

    # Load environment variables from .env file
    env_vars = dotenv_values(env_path) if env_path.exists() else {}

    # Build combined environment: OS env + .env file (file takes precedence)
    import os
    combined_env = dict(os.environ)
    combined_env.update(env_vars)

    # Load YAML config - fall back to sample if main config doesn't exist
    data: dict[str, Any] = {}
    actual_config_path = config_path

    if config_path.exists():
        actual_config_path = config_path
    else:
        # Try sample config as fallback
        sample_path = config_path.with_suffix(".sample.yaml")
        if not sample_path.exists():
            sample_path = config_path.parent / "config.sample.yaml"

        if sample_path.exists():
            logger.warning(
                "Config file '%s' not found, using sample config '%s'. "
                "Copy it to create your own config.",
                config_path,
                sample_path,
            )
            actual_config_path = sample_path

    if actual_config_path.exists():
        with open(actual_config_path) as f:
            loaded = yaml.safe_load(f)
            if loaded:
                data = loaded

    # Resolve environment variables in config
    try:
        data = resolve_env_vars(data, combined_env)
    except Exception as e:
        raise ConfigError(f"Failed to resolve environment variables: {e}")

    # Get API key - check resolved config first, then env
    api_key = data.get("llm", {}).get("api_key", "") or combined_env.get("OPENAI_API_KEY", "")

    # Validate API key
    if not api_key:
        raise ConfigError("OPENAI_API_KEY is required. Set it in .env file, environment, or config.yaml.")

    # Build config (pass api_key explicitly for backward compatibility)
    config = _build_config(data, api_key)

    # Validate log level
    if config.filters.min_level.upper() not in VALID_LOG_LEVELS:
        raise ConfigError(
            f"Invalid min_level '{config.filters.min_level}'. "
            f"Must be one of: {', '.join(sorted(VALID_LOG_LEVELS))}"
        )

    return config
