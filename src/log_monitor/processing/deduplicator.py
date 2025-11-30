"""Episode deduplication - grouping repeated episodes."""

from log_monitor.config import DeduplicationConfig
from log_monitor.models import DeduplicatedEpisode, Episode


class EpisodeDeduplicator:
    """Groups duplicate episodes by signature.

    Signature is based on container + first event message.
    Grouped episodes are represented by one example with
    occurrence count and time range metadata.
    """

    def __init__(self, config: DeduplicationConfig) -> None:
        """Initialize deduplicator.

        Args:
            config: Deduplication configuration.
        """
        self.config = config

    def deduplicate(self, episodes: list[Episode]) -> list[DeduplicatedEpisode]:
        """Deduplicate episodes by signature.

        Args:
            episodes: List of episodes to deduplicate.

        Returns:
            List of deduplicated episodes.
        """
        if not episodes:
            return []

        if not self.config.enabled:
            return [DeduplicatedEpisode.from_single(ep) for ep in episodes]

        # Group episodes by signature
        groups: dict[str, list[Episode]] = {}
        for episode in episodes:
            sig = self._signature(episode)
            if sig not in groups:
                groups[sig] = []
            groups[sig].append(episode)

        # Convert groups to DeduplicatedEpisode
        result: list[DeduplicatedEpisode] = []
        for sig, group in groups.items():
            if len(group) >= self.config.min_occurrences:
                # Group meets threshold - create single deduplicated entry
                result.append(self._create_grouped(group))
            else:
                # Below threshold - keep as individual episodes
                for ep in group:
                    result.append(DeduplicatedEpisode.from_single(ep))

        # Sort by first occurrence time
        result.sort(key=lambda d: d.first_occurrence)
        return result

    def _signature(self, episode: Episode) -> str:
        """Generate signature for episode grouping.

        Signature is container + first event message.
        """
        first_message = episode.events[0].message if episode.events else ""
        return f"{episode.container}:{first_message}"

    def _create_grouped(self, episodes: list[Episode]) -> DeduplicatedEpisode:
        """Create a grouped DeduplicatedEpisode from multiple episodes."""
        # Use first episode as representative
        representative = episodes[0]

        # Find time range across all episodes
        first_occurrence = min(ep.start_time for ep in episodes)
        last_occurrence = max(ep.end_time for ep in episodes)

        return DeduplicatedEpisode(
            representative=representative,
            occurrence_count=len(episodes),
            first_occurrence=first_occurrence,
            last_occurrence=last_occurrence,
        )
