"""Model adapters and factory, tested against fake SDK clients (no network, no keys)."""
import json
from types import SimpleNamespace as NS

import pytest

from app.llm.anthropic_client import AnthropicClient
from app.llm.base import ConfigError, LLMError, ToolCall
from app.llm.demo_client import DemoClient
from app.llm.factory import build_llm
from app.llm.openai_client import OpenAIClient

SPECS = [{"name": "get_records", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
CONVO = [
    {"role": "user", "content": "q"},
    {"role": "assistant", "text": "let me look", "tool_calls": [ToolCall("a1", "get_records", {"open_only": True}),
                                                               ToolCall("a2", "consult_playbook", {"section": "02"})], "raw": None},
    {"role": "tool", "tool_call_id": "a1", "name": "get_records", "content": "{}"},
    {"role": "tool", "tool_call_id": "a2", "name": "consult_playbook", "content": "{}"},
]


class FakeAnthropic:
    def __init__(self, response):
        self.calls = []
        create = lambda path: (lambda **kw: (self.calls.append((path, kw)), response)[1])  # noqa: E731
        self.messages = NS(create=create("messages"))
        self.beta = NS(messages=NS(create=create("beta")))


def a_response(stop="end_turn", *blocks):
    return NS(stop_reason=stop, content=list(blocks))


TEXT = lambda t: NS(type="text", text=t)  # noqa: E731
USE = lambda i, n, a: NS(type="tool_use", id=i, name=n, input=a)  # noqa: E731


# ---- Anthropic ------------------------------------------------------------------------
def test_anthropic_converts_messages_and_groups_tool_results():
    out = AnthropicClient._convert(CONVO)
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert [b["type"] for b in out[1]["content"]] == ["text", "tool_use", "tool_use"]
    assert [b["tool_use_id"] for b in out[2]["content"]] == ["a1", "a2"]      # both results in ONE user message


def test_anthropic_sends_raw_assistant_content_back_unchanged():
    thinking = NS(type="thinking", thinking="", signature="sig")
    convo = [CONVO[0], {**CONVO[1], "raw": [thinking, USE("a1", "get_records", {})]}, CONVO[2]]
    out = AnthropicClient._convert(convo)
    assert out[1]["content"][0] is thinking


def test_anthropic_defaults_to_current_model_and_uses_refusal_fallback():
    fake = FakeAnthropic(a_response("tool_use", TEXT("hi"), USE("x1", "get_records", {"city": "Pune"})))
    c = AnthropicClient(client=fake, effort="high")
    resp = c.complete("sys", CONVO[:1], SPECS)
    path, kw = fake.calls[0]
    assert c.model == "claude-opus-5-5" and path == "beta"
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"] == {"effort": "high"} and kw["system"] == "sys"
    assert kw["tools"] == [{"name": "get_records", "description": "d", "input_schema": SPECS[0]["input_schema"]}]
    assert "temperature" not in kw and "thinking" not in kw and "tool_choice" not in kw
    assert resp.text == "hi" and resp.tool_calls == [ToolCall("x1", "get_records", {"city": "Pune"})] and resp.raw


def test_anthropic_plain_endpoint_when_fallback_disabled():
    fake = FakeAnthropic(a_response("end_turn", TEXT("done")))
    c = AnthropicClient(model="claude-sonnet-5-5", client=fake, refusal_fallback=False)
    assert c.complete("s", CONVO[:1], SPECS).text == "done"
    assert fake.calls[0][0] == "messages" and "fallbacks" not in fake.calls[0][1] and "output_config" not in fake.calls[0][1]


def test_anthropic_refusal_and_truncation():
    assert AnthropicClient(client=FakeAnthropic(a_response("refusal"))).complete("s", CONVO[:1], SPECS).refused
    with pytest.raises(LLMError, match="output tokens"):
        AnthropicClient(client=FakeAnthropic(a_response("max_tokens"))).complete("s", CONVO[:1], SPECS)


# ---- OpenAI-compatible ------------------------------------------------------------------
def fake_openai(message, finish="stop"):
    calls = []

    def create(**kw):
        calls.append(kw)
        return NS(choices=[NS(finish_reason=finish, message=message)])
    return NS(chat=NS(completions=NS(create=create))), calls


def test_openai_converts_and_parses_tool_calls():
    msg = NS(content=None, tool_calls=[NS(id="c1", function=NS(name="get_records", arguments='{"city": "Pune"}'))])
    fake, calls = fake_openai(msg, "tool_calls")
    resp = OpenAIClient(model="m", client=fake).complete("sys", CONVO, SPECS)
    sent = calls[0]
    assert sent["model"] == "m" and sent["messages"][0] == {"role": "system", "content": "sys"}
    assistant = sent["messages"][2]
    assert assistant["tool_calls"][0]["function"] == {"name": "get_records", "arguments": json.dumps({"open_only": True})}
    assert [m["role"] for m in sent["messages"][3:]] == ["tool", "tool"]
    assert sent["tools"][0]["function"]["parameters"] == SPECS[0]["input_schema"]
    assert resp.tool_calls == [ToolCall("c1", "get_records", {"city": "Pune"})]


def test_openai_bad_tool_arguments_become_a_tool_error_not_a_crash():
    msg = NS(content=None, tool_calls=[NS(id="c1", function=NS(name="get_records", arguments="{not json"))])
    resp = OpenAIClient(model="m", client=fake_openai(msg)[0]).complete("s", CONVO[:1], SPECS)
    assert resp.tool_calls[0].arguments == {"_invalid_arguments": "{not json"}


def test_openai_requires_a_model():
    with pytest.raises(ConfigError, match="LLM_MODEL"):
        OpenAIClient(model=None, client=object())


# ---- factory -------------------------------------------------------------------------------
def test_factory_defaults_to_demo(repo):
    llm = build_llm(repo, {})
    assert isinstance(llm, DemoClient) and llm.is_simulated and llm.describe()["simulated"] is True


def test_factory_builds_anthropic_from_env(repo):
    llm = build_llm(repo, {"LLM_PROVIDER": "Anthropic", "ANTHROPIC_API_KEY": "placeholder", "ANTHROPIC_REFUSAL_FALLBACK": "false"})
    assert isinstance(llm, AnthropicClient) and llm.model == "claude-opus-5-5" and llm.refusal_fallback is False
    assert llm.describe() == {"provider": "anthropic", "model": "claude-opus-5-5", "simulated": False}


def test_factory_model_override(repo):
    assert build_llm(repo, {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-sonnet-5-5", "ANTHROPIC_API_KEY": "x"}).model == "claude-sonnet-5-5"


def test_factory_openai(repo, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="LLM_MODEL"):
        build_llm(repo, {"LLM_PROVIDER": "openai"})
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        build_llm(repo, {"LLM_PROVIDER": "openai", "LLM_MODEL": "m"})
    llm = build_llm(repo, {"LLM_PROVIDER": "openai", "LLM_MODEL": "m", "OPENAI_API_KEY": "x", "OPENAI_BASE_URL": "http://localhost:1/v1"})
    assert isinstance(llm, OpenAIClient) and llm.model == "m"


def test_factory_rejects_unknown_provider(repo):
    with pytest.raises(ConfigError, match="Unknown LLM_PROVIDER"):
        build_llm(repo, {"LLM_PROVIDER": "bogus"})
