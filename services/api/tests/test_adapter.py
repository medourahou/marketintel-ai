"""Tests for the LLM adapter (app/adapter.py).

Most tests need no model: they use a saved real Ollama answer (a fixture),
hand-made answers, or the FakeClient. One test calls the real Ollama and is
skipped if it is not running.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.adapter import FakeClient, LLMReply, LLMResponseError, LLMUnavailableError, OllamaClient, create_client
from app.tools.search import TOOL_DESCRIPTION, TOOL_NAME, SearchRequest
from app import llm_config

OLLAMA_URL = "http://localhost:11434"
MODEL = "qwen3:30b-a3b"
FIXTURES = Path(__file__).parent / "fixtures"


def _ollama_is_running() -> bool:
    """True if an Ollama server answers on OLLAMA_URL."""
    try:
        return httpx.get(OLLAMA_URL, timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


requires_ollama = pytest.mark.skipif(
    not _ollama_is_running(), reason=f"Ollama is not running on {OLLAMA_URL}"
)


def _search_tool() -> dict:
    """The real description of search_reviews, as the agent will send it."""
    return {
        "name": TOOL_NAME,
        "description": TOOL_DESCRIPTION,
        "parameters": SearchRequest.model_json_schema(),
    }


# ---------------------------------------------------------------------------
# No model needed
# ---------------------------------------------------------------------------


def test_parse_tool_call_fixture() -> None:
    data = json.loads((FIXTURES / "ollama_tool_call.json").read_text())
    client = OllamaClient(model=MODEL)

    reply = client._parse_response(data, latency_ms=0)

    assert reply.stop_reason == "tool_call"
    assert reply.text is None
    assert reply.thinking  # the fixture contains the model's reasoning
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].name == "search_reviews"
    assert reply.tool_calls[0].arguments["query"] == "leak"
    assert reply.tool_calls[0].id  # an id was created, even though Ollama sends none
    assert reply.input_tokens > 0 and reply.output_tokens > 0


def test_parse_text_answer() -> None:
    data = {
        "model": MODEL,
        "message": {"role": "assistant", "content": "Hello!"},
        "done_reason": "stop",
        "prompt_eval_count": 17,
        "eval_count": 5,
    }
    client = OllamaClient(model=MODEL)

    reply = client._parse_response(data, latency_ms=12.5)

    assert reply.text == "Hello!"
    assert reply.tool_calls == []
    assert reply.stop_reason == "end"
    assert reply.input_tokens == 17
    assert reply.output_tokens == 5
    assert reply.latency_ms == 12.5


def test_build_request_includes_tools() -> None:
    client = OllamaClient(model=MODEL)
    tool = _search_tool()
    messages = [{"role": "user", "content": "Find leak reviews"}]

    request = client._build_request(messages, [tool])

    assert request["model"] == MODEL
    assert request["stream"] is False
    assert request["messages"] == [{"role": "user", "content": "Find leak reviews"}]
    assert request["tools"] == [{"type": "function", "function": tool}]


def test_fake_client_returns_replies_in_order() -> None:
    first = LLMReply(text="one", stop_reason="end", model="fake")
    second = LLMReply(text="two", stop_reason="end", model="fake")
    fake = FakeClient([first, second])
    messages = [{"role": "user", "content": "hi"}]

    assert fake.chat(messages).text == "one"
    assert fake.chat(messages).text == "two"
    with pytest.raises(LLMResponseError):
        fake.chat(messages)  # no prepared replies left

    assert len(fake.calls) == 3  # every call was recorded


def test_unreachable_server_raises() -> None:
    # Port 1: nothing runs there, so the connection is refused at once.
    client = OllamaClient(model=MODEL, url="http://localhost:1", max_retries=0)

    with pytest.raises(LLMUnavailableError):
        client.chat([{"role": "user", "content": "hi"}])


# ---------------------------------------------------------------------------
# Real model (skipped if Ollama is not running)
# ---------------------------------------------------------------------------


@requires_ollama
def test_real_ollama_asks_for_search_tool() -> None:
    client = OllamaClient(model=MODEL, timeout_seconds=120)
    messages = [{"role": "user", "content": "Find reviews where Whirlpool water filters leak."}]

    reply = client.chat(messages, tools=[_search_tool()])

    assert reply.stop_reason == "tool_call"
    assert reply.tool_calls, "the model should ask for a tool"
    call = reply.tool_calls[0]
    assert call.name == "search_reviews"
    assert "leak" in str(call.arguments.get("query", "")).lower()
    
def test_create_client_fake() -> None:
    assert isinstance(create_client("fake"), FakeClient)


def test_create_client_ollama_uses_settings() -> None:
    client = create_client("ollama")

    assert isinstance(client, OllamaClient)
    assert client.model == llm_config.LLM_MODEL
    assert client.url == llm_config.OLLAMA_URL


def test_create_client_reads_provider_from_settings(monkeypatch) -> None:
    monkeypatch.setattr(llm_config, "LLM_PROVIDER", "fake")

    assert isinstance(create_client(), FakeClient)


def test_create_client_unknown_provider() -> None:
    with pytest.raises(ValueError):
        create_client("xyz")