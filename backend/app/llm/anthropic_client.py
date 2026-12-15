"""Anthropic (Claude) adapter using the official SDK."""
from __future__ import annotations

import anthropic

from .base import ConfigError, LLMClient, LLMError, LLMResponse, ToolCall

DEFAULT_MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000


class AnthropicClient(LLMClient):
    provider = "anthropic"

    def __init__(self, model: str | None = None, api_key: str | None = None, effort: str | None = None,
                 refusal_fallback: bool = True, client: anthropic.Anthropic | None = None):
        self.model = model or DEFAULT_MODEL
        self.effort = effort or None            # low|medium|high|xhigh|max; None = model default
        self.refusal_fallback = refusal_fallback
        # With no explicit key the SDK resolves ANTHROPIC_API_KEY or an `ant auth login` profile.
        self._client = client or anthropic.Anthropic(api_key=api_key or None)

    # -- neutral -> Anthropic ---------------------------------------------------
    @staticmethod
    def _convert(messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        pending_results: list[dict] = []

        def flush():
            if pending_results:
                out.append({"role": "user", "content": list(pending_results)})
                pending_results.clear()

        for m in messages:
            if m["role"] == "tool":
                pending_results.append({"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]})
                continue
            flush()
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            else:  # assistant
                if m.get("raw") is not None:
                    content = m["raw"]          # sent back unchanged (keeps thinking blocks valid)
                else:
                    content = []
                    if m.get("text"):
                        content.append({"type": "text", "text": m["text"]})
                    for tc in m.get("tool_calls", []):
                        content.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments})
                out.append({"role": "assistant", "content": content})
        flush()
        return out

    # -- call -------------------------------------------------------------------
    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        kwargs: dict = dict(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=self._convert(messages),
            tools=[{"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]} for t in tools],
        )
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        try:
            if self.refusal_fallback:
                # Server-side refusal fallback: if a safety classifier declines, the API re-runs on a fallback model.
                resp = self._client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
            else:
                resp = self._client.messages.create(**kwargs)
        except anthropic.AuthenticationError:
            raise ConfigError("Anthropic authentication failed. Set ANTHROPIC_API_KEY (or run `ant auth login`).") from None
        except anthropic.NotFoundError:
            raise LLMError(f"Anthropic model '{self.model}' was not found. Check LLM_MODEL.") from None
        except anthropic.RateLimitError:
            raise LLMError("Anthropic rate limit reached after retries. Try again shortly.") from None
        except anthropic.APIConnectionError:
            raise LLMError("Could not reach the Anthropic API. Check your network connection.") from None
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error ({exc.status_code}): {exc.message}") from None

        if resp.stop_reason == "refusal":
            return LLMResponse(text="The model declined to answer this request.", refused=True)
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(id=b.id, name=b.name, arguments=dict(b.input or {})) for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason == "max_tokens" and not calls and not text:
            raise LLMError("The model ran out of output tokens before answering.")
        return LLMResponse(text=text, tool_calls=calls, raw=list(resp.content))
