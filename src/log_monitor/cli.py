"""Command-line interface for log-monitor."""

import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import click

from log_monitor.config import ConfigError, load_config
from log_monitor.llm.openai import OpenAIClient
from log_monitor.output.email import EmailSender
from log_monitor.output.markdown import MarkdownWriter
from log_monitor.processing import Chunker, EpisodeBuilder, EpisodeDeduplicator, LogFilter, LogParser
from log_monitor.sources.docker import DockerLogSource
from log_monitor.sources.file import FileLogSource
from log_monitor.sources.journald import JournaldLogSource
from log_monitor.sources.syslog import SyslogFileSource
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
    "-v",
    "--verbose",
    is_flag=True,
    help="Enable verbose output.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be sent to LLM without making API calls.",
)
@click.option(
    "--episode-limit",
    type=int,
    default=None,
    help="Limit number of episodes to process (for testing).",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["markdown", "json"]),
    default=None,
    help="Output format. Defaults to config setting or 'markdown'.",
)
@click.option(
    "--email",
    "send_email",
    is_flag=True,
    help="Send report via email (requires email config).",
)
@click.option(
    "--dump-episodes",
    type=click.Path(path_type=Path),
    help="Dump episodes as JSONL to file (skips LLM). Use '-' for stdout.",
)
def analyze(
    start: str | None,
    end: str | None,
    containers: str | None,
    config_path: Path | None,
    env_path: Path | None,
    verbose: bool,
    dry_run: bool,
    episode_limit: int | None,
    output_format: str | None,
    send_email: bool,
    dump_episodes: Path | None,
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

        # Determine output format (CLI overrides config)
        format_to_use = output_format or config.output.format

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
        parser = LogParser()
        log_filter = LogFilter(config.filters)
        episode_builder = EpisodeBuilder(config.processing.episode)
        chunker = Chunker(config.processing.chunking)
        llm_client = OpenAIClient(config.llm)
        summarizer = Summarizer(llm_client)
        writer = MarkdownWriter(config.output)

        # Initialize all configured log sources
        sources = []

        # Docker source
        docker_source = DockerLogSource(config.docker)
        sources.append(("docker", docker_source))

        # File sources
        if config.files.enabled:
            file_source = FileLogSource(config.files)
            sources.append(("files", file_source))

        # System log sources
        if config.system_logs.journald.enabled:
            journald_source = JournaldLogSource(config.system_logs)
            sources.append(("journald", journald_source))

        # Syslog file sources (auth, cron, kernel)
        if any([
            config.system_logs.auth.enabled,
            config.system_logs.cron.enabled,
            config.system_logs.kernel.enabled,
        ]):
            syslog_source = SyslogFileSource(config.system_logs)
            sources.append(("syslog", syslog_source))

        # Fetch from all sources
        logger.info("Fetching logs from %d sources...", len(sources))
        raw_logs: list[tuple[str, str]] = []
        for source_name, source in sources:
            try:
                source_logs = source.fetch_logs(start_time, end_time)
                logger.info("Fetched %d lines from %s", len(source_logs), source_name)
                raw_logs.extend(source_logs)
            except Exception as e:
                logger.warning("Failed to fetch from %s: %s", source_name, e)

        logger.info("Fetched %d total raw log lines", len(raw_logs))

        if not raw_logs:
            click.echo("No logs found for the specified time window.")
            return

        # Process logs
        logger.info("Parsing logs...")
        events = parser.parse(raw_logs)
        logger.info("Parsed %d events", len(events))

        # Build episodes first (before filtering) to preserve context
        logger.info("Building episodes...")
        all_episodes = episode_builder.build(events)
        logger.info("Created %d episodes from all events", len(all_episodes))

        # Filter at episode level - keep entire episode if it contains important events
        # This preserves context (INFO logs around errors)
        logger.info("Filtering episodes (keeping context around warnings/errors)...")
        episodes = log_filter.apply_to_episodes(all_episodes)
        logger.info(
            "Kept %d episodes containing important events (from %d total)",
            len(episodes),
            len(all_episodes),
        )

        if not episodes:
            click.echo("No episodes with important events found.")
            return

        # Deduplicate episodes
        logger.info("Deduplicating episodes...")
        deduplicator = EpisodeDeduplicator(config.processing.deduplication)
        deduplicated_episodes = deduplicator.deduplicate(episodes)
        unique_count = len(deduplicated_episodes)
        total_occurrences = sum(d.occurrence_count for d in deduplicated_episodes)
        logger.info(
            "Deduplicated to %d unique episodes (%d total occurrences)",
            unique_count,
            total_occurrences,
        )

        # Apply episode limit if specified (now on deduplicated episodes)
        if episode_limit is not None and episode_limit > 0:
            deduplicated_episodes = deduplicated_episodes[:episode_limit]
            logger.info("Limited to %d episodes (--episode-limit)", episode_limit)

        # Count events in deduplicated episodes for reporting
        filtered_events = [e for ep in deduplicated_episodes for e in ep.events]
        logger.info("Total events in deduplicated episodes: %d", len(filtered_events))

        # Dump episodes mode - output JSONL without LLM
        if dump_episodes:
            _dump_episodes_jsonl(deduplicated_episodes, dump_episodes)
            return

        logger.info("Chunking episodes...")
        chunks = chunker.chunk_deduplicated(deduplicated_episodes)
        logger.info("Created %d chunks", len(chunks))

        # Dry run mode - show what would be sent without calling LLM
        if dry_run:
            _print_dry_run_output(
                raw_logs=raw_logs,
                events=events,
                all_episodes=all_episodes,
                filtered_episodes=episodes,
                deduplicated_episodes=deduplicated_episodes,
                chunks=chunks,
                config=config,
                start_time=start_time,
                end_time=end_time,
            )
            return

        # Summarize
        logger.info("Generating summary with LLM...")
        summary = summarizer.summarize(chunks, date_str, output_format=format_to_use)

        # Write output based on format
        containers_analyzed = list(set(e.container for e in filtered_events))
        if format_to_use == "json":
            from log_monitor.output.json import JsonWriter
            json_writer = JsonWriter(config.output)
            output_path = json_writer.write(
                content=summary,  # Already a dict for JSON
                date=date_str,
                start_time=start_time,
                end_time=end_time,
                containers=containers_analyzed,
                event_count=len(filtered_events),
            )
        else:
            output_path = writer.write(
                content=summary,
                date=date_str,
                start_time=start_time,
                end_time=end_time,
                containers=containers_analyzed,
                event_count=len(filtered_events),
            )

        click.echo(f"Summary written to: {output_path}")

        # Send email if requested (only for markdown format)
        if send_email and format_to_use == "markdown":
            if config.email.enabled:
                logger.info("Sending email report...")
                email_sender = EmailSender(config.email)
                email_sender.send(markdown_content=summary, date=date_str)
                click.echo("Email sent successfully.")
            else:
                click.echo("Warning: --email specified but email not configured", err=True)
        elif send_email and format_to_use == "json":
            click.echo("Warning: --email not supported with JSON format", err=True)

    except ConfigError as e:
        click.echo(f"Configuration error: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        logger.exception("Error during analysis")
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


def _print_dry_run_output(
    raw_logs: list[str],
    events: list,
    all_episodes: list,
    filtered_episodes: list,
    deduplicated_episodes: list,
    chunks: list,
    config,
    start_time,
    end_time,
) -> None:
    """Print dry-run output showing what would be sent to LLM."""
    from log_monitor.models import Chunk, DeduplicatedEpisode, Episode

    # Calculate totals
    total_tokens = sum(c.estimated_tokens for c in chunks)
    events_in_filtered = [e for ep in filtered_episodes for e in ep.events]
    events_in_deduped = [e for ep in deduplicated_episodes for e in ep.events]
    containers = list(set(e.container for e in events_in_filtered))
    total_occurrences = sum(d.occurrence_count for d in deduplicated_episodes)
    duplicate_count = sum(1 for d in deduplicated_episodes if d.is_duplicate)

    # Header
    click.echo("=" * 70)
    click.echo("DRY RUN - No LLM calls will be made")
    click.echo("=" * 70)
    click.echo()

    # Pipeline statistics
    click.echo("## Pipeline Statistics")
    click.echo(f"  Time window: {start_time.isoformat()} to {end_time.isoformat()}")
    click.echo(f"  Raw log lines: {len(raw_logs):,}")
    click.echo(f"  Parsed events: {len(events):,}")
    click.echo(f"  Episodes (all): {len(all_episodes):,}")
    click.echo(f"  Episodes with warnings/errors: {len(filtered_episodes):,} (kept {len(filtered_episodes)/len(all_episodes)*100:.1f}%)" if all_episodes else "  Episodes kept: 0")
    click.echo(f"  Events in kept episodes: {len(events_in_filtered):,} (includes context)")
    click.echo()

    # Deduplication statistics
    click.echo("## Deduplication Statistics")
    click.echo(f"  Unique episodes after deduplication: {len(deduplicated_episodes):,}")
    click.echo(f"  Episodes that were duplicates: {duplicate_count:,}")
    click.echo(f"  Total occurrences represented: {total_occurrences:,}")
    reduction = (1 - len(deduplicated_episodes) / len(filtered_episodes)) * 100 if filtered_episodes else 0
    click.echo(f"  Reduction: {reduction:.1f}%")
    click.echo()

    # Chunking statistics
    click.echo("## Chunking Statistics")
    click.echo(f"  Chunks created: {len(chunks):,}")
    click.echo(f"  Total estimated tokens: {total_tokens:,}")
    click.echo(f"  Containers: {', '.join(containers) or 'none'}")
    click.echo()

    # LLM configuration
    click.echo("## LLM Configuration")
    click.echo(f"  Provider: {config.llm.provider}")
    click.echo(f"  Model: {config.llm.model}")
    click.echo(f"  Max tokens/chunk summary: {config.llm.max_chunk_summary_tokens}")
    click.echo(f"  Max tokens/daily summary: {config.llm.max_daily_summary_tokens}")
    click.echo()

    # Cost estimate (rough, based on gpt-4o-mini pricing)
    input_tokens = total_tokens + (len(chunks) * 500)  # logs + system prompts
    output_tokens = len(chunks) * config.llm.max_chunk_summary_tokens + config.llm.max_daily_summary_tokens
    # gpt-4o-mini: $0.15/1M input, $0.60/1M output
    estimated_cost = (input_tokens * 0.15 / 1_000_000) + (output_tokens * 0.60 / 1_000_000)
    click.echo("## Estimated Cost (gpt-4o-mini)")
    click.echo(f"  Input tokens: ~{input_tokens:,}")
    click.echo(f"  Output tokens: ~{output_tokens:,}")
    click.echo(f"  Estimated cost: ~${estimated_cost:.4f}")
    click.echo()

    # Show chunk breakdown
    click.echo("## Chunk Breakdown")
    for i, chunk in enumerate(chunks, 1):
        if chunk.deduplicated_episodes:
            click.echo(f"  Chunk {i}: {len(chunk.deduplicated_episodes)} unique episodes, {chunk.total_events} events, {chunk.total_occurrences} total occurrences, ~{chunk.estimated_tokens:,} tokens")
        else:
            click.echo(f"  Chunk {i}: {len(chunk.episodes)} episodes, {chunk.total_events} events, ~{chunk.estimated_tokens:,} tokens")
    click.echo()

    # Show what would be sent to LLM for first chunk (preview)
    if chunks:
        click.echo("## Preview: First Chunk Content (what would be sent to LLM)")
        click.echo("-" * 70)
        chunk = chunks[0]

        # Handle deduplicated episodes
        if chunk.deduplicated_episodes:
            for deduped in chunk.deduplicated_episodes:
                if deduped.is_duplicate:
                    first_time = deduped.first_occurrence.strftime("%H:%M:%S")
                    last_time = deduped.last_occurrence.strftime("%H:%M:%S")
                    click.echo(f"--- Episode ({deduped.container}) [Occurred {deduped.occurrence_count} times: {first_time} - {last_time}] ---")
                else:
                    click.echo(f"--- Episode ({deduped.container}) ---")
                for event in deduped.events:
                    click.echo(
                        f"[{event.timestamp.strftime('%H:%M:%S')}] "
                        f"[{event.level}] {event.message[:200]}{'...' if len(event.message) > 200 else ''}"
                    )
                click.echo()
        else:
            # Original format for non-deduplicated episodes
            for episode in chunk.episodes:
                click.echo(f"--- Episode ({episode.container}) ---")
                for event in episode.events:
                    click.echo(
                        f"[{event.timestamp.strftime('%H:%M:%S')}] "
                        f"[{event.level}] {event.message[:200]}{'...' if len(event.message) > 200 else ''}"
                    )
                click.echo()
        click.echo("-" * 70)

        if len(chunks) > 1:
            click.echo(f"\n(+ {len(chunks) - 1} more chunks not shown)")

    click.echo()
    click.echo("To run the full analysis, remove the --dry-run flag.")


def _dump_episodes_jsonl(
    episodes: list,
    output_path: Path,
) -> None:
    """Dump episodes as JSONL for analysis.

    Args:
        episodes: List of DeduplicatedEpisode objects.
        output_path: Path to write JSONL file, or Path('-') for stdout.
    """
    import json

    def episode_to_dict(ep) -> dict:
        """Convert a DeduplicatedEpisode to a dict."""
        return {
            "container": ep.container,
            "occurrence_count": ep.occurrence_count,
            "first_occurrence": ep.first_occurrence.isoformat(),
            "last_occurrence": ep.last_occurrence.isoformat(),
            "event_count": len(ep.events),
            "events": [
                {
                    "timestamp": e.timestamp.isoformat(),
                    "level": e.level,
                    "message": e.message,
                }
                for e in ep.events
            ],
        }

    # Write to stdout or file
    if str(output_path) == "-":
        for ep in episodes:
            click.echo(json.dumps(episode_to_dict(ep)))
    else:
        with open(output_path, "w") as f:
            for ep in episodes:
                f.write(json.dumps(episode_to_dict(ep)) + "\n")
        click.echo(f"Dumped {len(episodes)} episodes to: {output_path}", err=True)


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
    now = datetime.now(UTC)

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
            dt = dt.replace(tzinfo=UTC)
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
            return dt.replace(tzinfo=UTC)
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
        click.echo(
            f"  API Key: {'***' + config.llm.api_key[-4:] if config.llm.api_key else 'not set'}"
        )

        click.echo("\nOutput Configuration:")
        click.echo(f"  Directory: {config.output.directory}")
        click.echo(f"  Filename format: {config.output.filename_format}")

    except ConfigError as e:
        click.echo(f"Configuration error: {e}", err=True)
        sys.exit(1)
