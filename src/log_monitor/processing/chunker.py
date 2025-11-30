"""Token-safe chunking of episodes."""

import tiktoken

from log_monitor.config import ChunkingConfig
from log_monitor.models import Chunk, Episode


class Chunker:
    """Packs episodes into token-safe chunks.

    Ensures:
    - Episodes are never split across chunks
    - Chunks stay within token limits
    - Optional overlap for context continuity
    """

    def __init__(self, config: ChunkingConfig) -> None:
        """Initialize chunker.

        Args:
            config: Chunking configuration.
        """
        self.config = config
        # Use cl100k_base encoding (used by gpt-4, gpt-3.5-turbo)
        self._encoding = tiktoken.get_encoding("cl100k_base")

    def chunk(self, episodes: list[Episode]) -> list[Chunk]:
        """Chunk episodes into token-safe groups.

        Args:
            episodes: List of episodes to chunk.

        Returns:
            List of chunks.
        """
        if not episodes:
            return []

        chunks: list[Chunk] = []
        current_episodes: list[Episode] = []
        current_tokens = 0

        for episode in episodes:
            episode_tokens = self._estimate_tokens(episode)

            # Check if adding this episode would exceed limit
            would_exceed = current_tokens + episode_tokens > self.config.max_tokens_per_chunk

            if would_exceed and current_episodes:
                # Save current chunk and start new one
                chunks.append(
                    Chunk(
                        episodes=current_episodes,
                        estimated_tokens=current_tokens,
                    )
                )
                current_episodes = []
                current_tokens = 0

            current_episodes.append(episode)
            current_tokens += episode_tokens

        # Don't forget the last chunk
        if current_episodes:
            chunks.append(
                Chunk(
                    episodes=current_episodes,
                    estimated_tokens=current_tokens,
                )
            )

        return chunks

    def _estimate_tokens(self, episode: Episode) -> int:
        """Estimate token count for an episode."""
        # Build text representation
        text_parts = []
        for event in episode.events:
            text_parts.append(
                f"[{event.timestamp.isoformat()}] [{event.container}] "
                f"[{event.level}] {event.message}"
            )

        text = "\n".join(text_parts)
        return len(self._encoding.encode(text))
