"""Configuration loading and validation."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values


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


@dataclass
class Config:
    """Main configuration object."""

    docker: DockerConfig = field(default_factory=DockerConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    output: OutputConfig = field(default_factory=OutputConfig)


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
    )

    return Config(
        docker=docker,
        filters=filters,
        processing=processing,
        llm=llm,
        output=output,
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
    # Determine paths
    if config_path is None:
        config_path = Path("config.yaml")
    if env_path is None:
        env_path = Path(".env")

    # Load environment variables
    env_vars = dotenv_values(env_path) if env_path.exists() else {}
    api_key = env_vars.get("OPENAI_API_KEY", "")

    # Load YAML config
    data: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path) as f:
            loaded = yaml.safe_load(f)
            if loaded:
                data = loaded

    # Validate API key
    if not api_key:
        raise ConfigError("OPENAI_API_KEY is required. Set it in .env file or environment.")

    # Build config
    config = _build_config(data, api_key)

    # Validate log level
    if config.filters.min_level.upper() not in VALID_LOG_LEVELS:
        raise ConfigError(
            f"Invalid min_level '{config.filters.min_level}'. "
            f"Must be one of: {', '.join(sorted(VALID_LOG_LEVELS))}"
        )

    return config
