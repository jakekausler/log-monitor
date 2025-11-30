"""Command-line interface for log-monitor."""

import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click

from log_monitor.config import load_config, ConfigError
from log_monitor.llm.openai import OpenAIClient
from log_monitor.output.markdown import MarkdownWriter
from log_monitor.processing import LogParser, LogFilter, EpisodeBuilder, Chunker
from log_monitor.sources.docker import DockerLogSource
from log_monitor.summarizer import Summarizer


def setup_logging(verbose: bool) -> None:
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stderr,
    )


@click.group()
@click.version_option()
def cli() -> None:
    """Homelab log monitoring with LLM-powered summaries."""
    pass


@cli.command()
@click.option(
    "--start",
    type=str,
    help="Start time (ISO format or 'yesterday'). Defaults to 24 hours ago.",
)
@click.option(
    "--end",
    type=str,
    help="End time (ISO format or 'now'). Defaults to now.",
)
@click.option(
    "--containers",
    type=str,
    help="Comma-separated container names to analyze.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, path_type=Path),
    help="Path to config.yaml. Defaults to ./config.yaml.",
)
@click.option(
    "--env",
    "env_path",
    type=click.Path(exists=True, path_type=Path),
    help="Path to .env file. Defaults to ./.env.",
)
@click.option(
    "-v", "--verbose",
    is_flag=True,
    help="Enable verbose output.",
)
def analyze(
    start: str | None,
    end: str | None,
    containers: str | None,
    config_path: Path | None,
    env_path: Path | None,
    verbose: bool,
) -> None:
    """Analyze Docker logs and generate summary.

    Fetches logs for the specified time window, processes them,
    and generates an LLM-powered summary.

    Examples:

        # Analyze last 24 hours
        log-monitor analyze

        # Analyze specific time range
        log-monitor analyze --start "2025-11-28 00:00" --end "2025-11-29 00:00"

        # Analyze specific containers
        log-monitor analyze --containers nginx,postgres
    """
    setup_logging(verbose)
    logger = logging.getLogger(__name__)

    try:
        # Load configuration
        logger.info("Loading configuration...")
        config = load_config(config_path=config_path, env_path=env_path)

        # Parse time window
        start_time, end_time = parse_time_window(start, end)
        date_str = start_time.strftime("%Y-%m-%d")

        logger.info(
            "Time window: %s to %s",
            start_time.isoformat(),
            end_time.isoformat(),
        )

        # Override container filters if specified
        if containers:
            container_list = [c.strip() for c in containers.split(",")]
            config.docker.containers.include = container_list
            logger.info("Analyzing containers: %s", container_list)

        # Initialize components
        source = DockerLogSource(config.docker)
        parser = LogParser()
        filter = LogFilter(config.filters)
        episode_builder = EpisodeBuilder(config.processing.episode)
        chunker = Chunker(config.processing.chunking)
        llm_client = OpenAIClient(config.llm)
        summarizer = Summarizer(llm_client)
        writer = MarkdownWriter(config.output)

        # Fetch logs
        logger.info("Fetching Docker logs...")
        raw_logs = source.fetch_logs(start_time, end_time)
        logger.info("Fetched %d raw log lines", len(raw_logs))

        if not raw_logs:
            click.echo("No logs found for the specified time window.")
            return

        # Process logs
        logger.info("Parsing logs...")
        events = parser.parse(raw_logs)
        logger.info("Parsed %d events", len(events))

        logger.info("Filtering logs...")
        filtered_events = filter.apply(events)
        logger.info("Kept %d events after filtering", len(filtered_events))

        if not filtered_events:
            click.echo("No events remaining after filtering.")
            return

        logger.info("Building episodes...")
        episodes = episode_builder.build(filtered_events)
        logger.info("Created %d episodes", len(episodes))

        logger.info("Chunking episodes...")
        chunks = chunker.chunk(episodes)
        logger.info("Created %d chunks", len(chunks))

        # Summarize
        logger.info("Generating summary with LLM...")
        summary = summarizer.summarize(chunks, date_str)

        # Write output
        containers_analyzed = list(set(e.container for e in filtered_events))
        output_path = writer.write(
            content=summary,
            date=date_str,
            start_time=start_time,
            end_time=end_time,
            containers=containers_analyzed,
            event_count=len(filtered_events),
        )

        click.echo(f"Summary written to: {output_path}")

    except ConfigError as e:
        click.echo(f"Configuration error: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        logger.exception("Error during analysis")
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


def parse_time_window(
    start: str | None,
    end: str | None,
) -> tuple[datetime, datetime]:
    """Parse start and end time strings.

    Args:
        start: Start time string or None for 24 hours ago.
        end: End time string or None for now.

    Returns:
        Tuple of (start_time, end_time) as datetime objects.
    """
    now = datetime.now(timezone.utc)

    # Parse end time
    if end is None or end.lower() == "now":
        end_time = now
    else:
        end_time = parse_datetime(end)

    # Parse start time
    if start is None:
        start_time = end_time - timedelta(hours=24)
    elif start.lower() == "yesterday":
        start_time = end_time - timedelta(days=1)
    else:
        start_time = parse_datetime(start)

    return start_time, end_time


def parse_datetime(s: str) -> datetime:
    """Parse datetime string in various formats."""
    # Try ISO format first
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        pass

    # Try common formats
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue

    raise ValueError(f"Could not parse datetime: {s}")


@cli.group()
def config() -> None:
    """Configuration commands."""
    pass


@config.command("validate")
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, path_type=Path),
    help="Path to config.yaml.",
)
@click.option(
    "--env",
    "env_path",
    type=click.Path(exists=True, path_type=Path),
    help="Path to .env file.",
)
def config_validate(
    config_path: Path | None,
    env_path: Path | None,
) -> None:
    """Validate configuration files."""
    try:
        config = load_config(config_path=config_path, env_path=env_path)
        click.echo("Configuration is valid!")
        click.echo(f"  LLM Provider: {config.llm.provider}")
        click.echo(f"  LLM Model: {config.llm.model}")
        click.echo(f"  Min Log Level: {config.filters.min_level}")
        click.echo(f"  Output Directory: {config.output.directory}")
    except ConfigError as e:
        click.echo(f"Configuration error: {e}", err=True)
        sys.exit(1)


@config.command("show")
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, path_type=Path),
    help="Path to config.yaml.",
)
@click.option(
    "--env",
    "env_path",
    type=click.Path(exists=True, path_type=Path),
    help="Path to .env file.",
)
def config_show(
    config_path: Path | None,
    env_path: Path | None,
) -> None:
    """Show current configuration."""
    try:
        config = load_config(config_path=config_path, env_path=env_path)

        click.echo("Docker Configuration:")
        click.echo(f"  Include containers: {config.docker.containers.include or 'all'}")
        click.echo(f"  Exclude containers: {config.docker.containers.exclude or 'none'}")

        click.echo("\nFilter Configuration:")
        click.echo(f"  Min level: {config.filters.min_level}")
        click.echo(f"  Exclude patterns: {config.filters.exclude_patterns or 'none'}")

        click.echo("\nProcessing Configuration:")
        click.echo(f"  Episode time gap: {config.processing.episode.time_gap_minutes} min")
        click.echo(f"  Max events/episode: {config.processing.episode.max_events_per_episode}")
        click.echo(f"  Max tokens/chunk: {config.processing.chunking.max_tokens_per_chunk}")

        click.echo("\nLLM Configuration:")
        click.echo(f"  Provider: {config.llm.provider}")
        click.echo(f"  Model: {config.llm.model}")
        click.echo(f"  API Key: {'***' + config.llm.api_key[-4:] if config.llm.api_key else 'not set'}")

        click.echo("\nOutput Configuration:")
        click.echo(f"  Directory: {config.output.directory}")
        click.echo(f"  Filename format: {config.output.filename_format}")

    except ConfigError as e:
        click.echo(f"Configuration error: {e}", err=True)
        sys.exit(1)
