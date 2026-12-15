"""OpenAI / OpenAI-compatible adapter (Chat Completions with function tools)."""
from __future__ import annotations

import json

import openai

from .base import ConfigError, LLMClient, LLMError, LLMResponse, ToolCall


class OpenAIClient(LLMClient):
    provider = "openai"

    def __init__(self, model: str | None, api_key: str | None = None, base_url: str | None = None,
                 client: openai.OpenAI | None = None):
        if not model:
            raise ConfigError("LLM_MODEL is required when LLM_PROVIDER=openai (for example a chat model your account can use).")
        self.model = model
        try:
            self._client = client or openai.OpenAI(api_key=api_key or None, base_url=base_url or None)
        except openai.OpenAIError:
            raise ConfigError("OPENAI_API_KEY is not set (or use OPENAI_BASE_URL with a local server).") from None

    @staticmethod
    def _convert(system: str, messages: list[dict]) -> list[dict]:
        out: list[dict] = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            else:
                msg: dict = {"role": "assistant", "content": m.get("text") or None}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)}}
                        for tc in m["tool_calls"]
                    ]
                out.append(msg)
        return out

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=self._convert(system, messages),
                tools=[{"type": "function",
                        "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
                       for t in tools],
            )
        except openai.AuthenticationError:
            raise ConfigError("OpenAI authentication failed. Check OPENAI_API_KEY.") from None
        except openai.NotFoundError:
            raise LLMError(f"Model '{self.model}' was not found. Check LLM_MODEL.") from None
        except openai.RateLimitError:
            raise LLMError("OpenAI rate limit reached. Try again shortly.") from None
        except openai.APIConnectionError:
            raise LLMError("Could not reach the model endpoint. Check OPENAI_BASE_URL and your network.") from None
        except openai.APIStatusError as exc:
            raise LLMError(f"Model API error ({exc.status_code}): {exc.message}") from None

        choice = resp.choices[0]
        if choice.finish_reason == "content_filter":
            return LLMResponse(text="The model declined to answer this request.", refused=True)
        calls = []
        for tc in choice.message.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError
            except ValueError:
                # Surfaces as a tool error the model can see and correct.
                args = {"_invalid_arguments": tc.function.arguments}
            calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))
        return LLMResponse(text=choice.message.content or "", tool_calls=calls)
