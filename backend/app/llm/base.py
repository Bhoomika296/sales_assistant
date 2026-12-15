"""Provider-neutral model interface.

The agent loop keeps the conversation in one neutral format; each adapter converts it
to its provider's wire format. Message shapes:

    {"role": "user",      "content": str}
    {"role": "assistant", "text": str, "tool_calls": [ToolCall, ...], "raw": <provider data or None>}
    {"role": "tool",      "tool_call_id": str, "name": str, "content": str}

`raw` carries the provider's own assistant content (for example Anthropic thinking
blocks) so it can be sent back unchanged within one tool loop.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    """The model call failed (auth, network, bad request). Message is safe to show; never includes keys."""


class ConfigError(LLMError):
    """The model is misconfigured (missing key or model name)."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None
    refused: bool = False


class LLMClient(ABC):
    provider: str = ""
    model: str = ""
    is_simulated: bool = False

    @abstractmethod
    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        """One model turn. `tools` use the registry's provider-neutral specs."""

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model, "simulated": self.is_simulated}
