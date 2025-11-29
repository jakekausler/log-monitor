"""LLM client abstraction."""

from log_monitor.llm.base import LLMClient
from log_monitor.llm.openai import OpenAIClient

__all__ = ["LLMClient", "OpenAIClient"]
