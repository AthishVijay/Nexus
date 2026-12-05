"""Pluggable AI provider interface. NEXUS works fully without any provider configured."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class AIError(Exception):
    """Safe-to-display AI error."""


class AINotConfigured(AIError):
    pass


@dataclass
class ChatMessage:
    role: str  # "user" | "assistant"
    content: str


class AIProvider(ABC):
    name: str = "base"
    label: str = "Base"

    @property
    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 1200) -> str: ...

    def test(self) -> str:
        return self.complete("Reply with exactly: OK", [ChatMessage("user", "ping")], max_tokens=16)


class NoProvider(AIProvider):
    name, label = "none", "Disabled"

    @property
    def configured(self) -> bool:
        return False

    def complete(self, system, messages, max_tokens=1200):
        raise AINotConfigured("AI is not set up. Add an Anthropic API key in Settings → AI.")


def build_provider(settings) -> AIProvider:
    from .anthropic_provider import AnthropicProvider
    if settings.get("ai_provider") == "anthropic":
        return AnthropicProvider(model=settings.get("ai_model") or None)
    return NoProvider()
