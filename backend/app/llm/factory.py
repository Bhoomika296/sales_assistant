"""Build the configured model client from environment variables."""
from __future__ import annotations

import os

from ..data.repository import Repository
from .base import ConfigError, LLMClient


def build_llm(repo: Repository, env: dict | None = None) -> LLMClient:
    env = os.environ if env is None else env
    provider = (env.get("LLM_PROVIDER") or "demo").strip().lower()
    model = (env.get("LLM_MODEL") or "").strip() or None

    if provider == "demo":
        from .demo_client import DemoClient
        return DemoClient(repo)
    if provider == "anthropic":
        from .anthropic_client import AnthropicClient
        return AnthropicClient(
            model=model,
            api_key=env.get("ANTHROPIC_API_KEY") or None,
            effort=(env.get("ANTHROPIC_EFFORT") or "").strip() or None,
            refusal_fallback=(env.get("ANTHROPIC_REFUSAL_FALLBACK") or "true").strip().lower() != "false",
        )
    if provider == "openai":
        from .openai_client import OpenAIClient
        return OpenAIClient(model=model, api_key=env.get("OPENAI_API_KEY") or None,
                            base_url=env.get("OPENAI_BASE_URL") or None)
    raise ConfigError(f"Unknown LLM_PROVIDER '{provider}'. Use demo, anthropic or openai.")
