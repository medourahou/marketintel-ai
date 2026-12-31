"""Talk to an AI model (LLM) through one simple interface.

The agent never talks to a model provider directly. It calls
``client.chat(messages, tools)`` and always gets back an ``LLMReply``,
whichever provider runs behind it.

Contents:
    ToolCall       one tool request from the model (id, name, arguments)
    LLMReply       what ``chat`` returns: text or tool calls, plus tokens and time
    LLMError       base error, and one subclass per kind of failure
    LLMClient      base class: every client must have a ``chat`` method
    OllamaClient   talks to a model running in Ollama (local GPU)
    FakeClient     returns prepared replies, for tests (no model needed)
    create_client  reads the settings and returns the right client

Not here (on purpose):
    - running tools or looping: that is the agent's job (agent.py)
"""
from __future__ import annotations 

import json
import time
import uuid
from typing import Any

import httpx
from pydantic import BaseModel, Field
from app import llm_config



class LLMClient:
    """Base class for every LLM client (Ollama, Fake, later Bedrock).

    It defines the one rule all clients follow: a ``chat`` method that
    takes messages and tools and returns an ``LLMReply``. Each subclass
    translates this simple format to its provider's format and back.

    The agent only depends on this class, so providers can be switched
    with a setting, without changing the agent.
    """

    def __init__(
        self,
        model: str,
        timeout_seconds: float = 60.0,
        max_retries: int = 2,
        temperature: float = 0.0,
    ) -> None:
        """Store the settings shared by all clients.

        Args:
            model: name of the model to use.
            timeout_seconds: maximum time to wait for one answer.
            max_retries: how many times to retry after a temporary
                failure (timeout, rate limit, server not reachable).
            temperature: randomness of the answers. 0 = repeatable,
                which is what tests and evals need.
        """
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.temperature = temperature

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMReply:
        """Send the conversation and the tools to the model, return its reply.

        Args:
            messages: the whole conversation, oldest first (the model has
                no memory). Each message is a dict with:
                - "role": "system", "user", "assistant" or "tool"
                - "content": the text
                - "tool_calls": only for an assistant message that asked for tools
                - "tool_call_id": only for a tool message, which call it answers
            tools: the tools the model may ask for. Each tool is a dict with
                "name", "description" and "parameters" (JSON Schema).
                None or empty = the model can only answer with text.

        Returns:
            LLMReply with either text or tool calls, plus token counts,
            latency and the model name.

        Raises:
            LLMTimeoutError: no answer within ``timeout_seconds``.
            LLMRateLimitError: too many requests, still failing after retries.
            LLMUnavailableError: the model server cannot be reached.
            LLMResponseError: the answer cannot be read.
        """
        raise NotImplementedError("Each client must write its own chat method.")
        


class LLMError(Exception):
    """Base class for all errors from an LLM client."""

class LLMTimeoutError(LLMError):
    """The model did not answer in time."""

class LLMRateLimitError(LLMError):
    """Too many requests (HTTP 429)."""

class LLMUnavailableError(LLMError):
    """The model server cannot be reached, or it had an internal error."""

class LLMRequestError(LLMError):
    """Our request is wrong (bad model name, bad format). Retrying won't help."""

class LLMResponseError(LLMError):
    """The answer from the model cannot be read."""


class ToolCall(BaseModel):
    """One tool request from the model."""

    id: str
    name: str
    arguments: dict[str, Any]


class LLMReply(BaseModel):
    """What every chat() returns."""

    text: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    stop_reason: str            # "end", "tool_call" or "max_tokens"
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    model: str
    thinking : str | None = None
    


class OllamaClient(LLMClient):
    """Talks to a model running in Ollama, through its HTTP API (/api/chat)."""

    def __init__(
        self,
        model: str,
        url: str = "http://localhost:11434",
        timeout_seconds: float = 60.0,
        max_retries: int = 2,
        temperature: float = 0.0,
    ) -> None:
        super().__init__(model, timeout_seconds, max_retries, temperature)
        self.url = url.rstrip("/")   # remove a trailing "/" so the URL joins cleanly

    def _to_ollama_message(self, message: dict) -> dict:
        """Translate one of our messages to Ollama's format."""
        result = {"role": message["role"], "content": message.get("content") or ""}

        if message.get("tool_calls"):
            result["tool_calls"] = [
                {"function": {"name": call["name"], "arguments": call["arguments"]}}
                for call in message["tool_calls"]
            ]
        return result

    def _build_request(self, messages: list[dict], tools: list[dict] | None) -> dict:
        """Build the JSON body Ollama expects."""
        request = {
            "model": self.model,
            "messages": [self._to_ollama_message(m) for m in messages],
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        if tools:
            request["tools"] = [
                {"type": "function", "function": tool}   # tool = {name, description, parameters}
                for tool in tools
            ]
        return request
    
    def _parse_tool_call(self, call: dict) -> ToolCall:
        """Turn one Ollama tool call into a ToolCall."""
        function = call.get("function") or {}
        name = function.get("name")
        arguments = function.get("arguments", {})

        if isinstance(arguments, str):           # some models send a JSON string
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as exc:
                raise LLMResponseError(f"Tool arguments are not valid JSON: {arguments}") from exc

        if not name or not isinstance(arguments, dict):
            raise LLMResponseError(f"Bad tool call from Ollama: {call}")

        call_id = call.get("id") or f"call_{uuid.uuid4().hex[:8]}"   # make an id if missing
        return ToolCall(id=call_id, name=name, arguments=arguments)

    def _parse_response(self, data: dict, latency_ms: float) -> LLMReply:
        """Turn Ollama's JSON answer into an LLMReply."""
        message = data.get("message")
        if not isinstance(message, dict):
            raise LLMResponseError(f"Ollama answer has no 'message': {data}")

        tool_calls = [self._parse_tool_call(c) for c in message.get("tool_calls") or []]

        if tool_calls:
            stop_reason = "tool_call"
        elif data.get("done_reason") == "length":
            stop_reason = "max_tokens"
        else:
            stop_reason = "end"

        return LLMReply(
            text=message.get("content") or None,
            thinking=message.get("thinking") or None,
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            input_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
            latency_ms=latency_ms,
            model=data.get("model", self.model),
            
        )
        
    def _post_once(self, request: dict) -> dict:
        """Send one request to Ollama and return its JSON answer."""
        try:
            response = httpx.post(f"{self.url}/api/chat", json=request, timeout=self.timeout_seconds)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Ollama did not answer within {self.timeout_seconds} s") from exc
        except httpx.ConnectError as exc:
            raise LLMUnavailableError(f"Cannot reach Ollama at {self.url}. Is it running?") from exc

        if response.status_code == 429:
            raise LLMRateLimitError("Ollama: too many requests")
        if response.status_code >= 500:
            raise LLMUnavailableError(f"Ollama server error {response.status_code}: {response.text}")
        if response.status_code >= 400:
            raise LLMRequestError(f"Ollama rejected the request {response.status_code}: {response.text}")

        try:
            return response.json()
        except ValueError as exc:
            raise LLMResponseError("Ollama did not return valid JSON") from exc
       
    def _post_with_retries(self, request: dict) -> dict:
        """Call _post_once, retrying temporary problems (timeout, 429, server down)."""
        for attempt in range(self.max_retries + 1):
            try:
                return self._post_once(request)
            except (LLMTimeoutError, LLMRateLimitError, LLMUnavailableError):
                if attempt == self.max_retries:
                    raise                  # no retries left
                time.sleep(2 ** attempt)   # wait 1 s, then 2 s

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMReply:
        """Send messages and tools to Ollama and return an LLMReply."""
        request = self._build_request(messages, tools)

        start = time.perf_counter()
        data = self._post_with_retries(request)
        latency_ms = (time.perf_counter() - start) * 1000

        return self._parse_response(data, latency_ms)
  
class FakeClient(LLMClient):
    """Returns replies prepared in advance, one per call. For tests: no model, no GPU."""

    def __init__(self, replies: list[LLMReply], model: str = "fake") -> None:
        """Store the prepared replies.

        Args:
            replies: the replies to return, in order (1st call → 1st reply, ...).
            model: name shown in the replies.
        """
        super().__init__(model)
        self.replies = list(replies)   # a copy, so the caller's list is not changed
        self.calls: list[dict] = []    # what was sent to chat(), so tests can check it

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMReply:
        """Record what was sent, then return the next prepared reply."""
        self.calls.append({"messages": list(messages), "tools": tools})

        if not self.replies:
            raise LLMResponseError("FakeClient: no prepared replies left")
        return self.replies.pop(0)
    
    
def create_client(provider: str | None = None) -> LLMClient:
    """Build the LLM client chosen in the settings (.env).

    Args:
        provider: "ollama" or "fake". None = use LLM_PROVIDER from the settings.
            Passing it directly is useful in tests.

    Raises:
        ValueError: if the provider name is unknown.
    """
    provider = (provider or llm_config.LLM_PROVIDER).lower()

    if provider == "ollama":
        return OllamaClient(
            model=llm_config.LLM_MODEL,
            url=llm_config.OLLAMA_URL,
            timeout_seconds=llm_config.LLM_TIMEOUT_SECONDS,
        )
    if provider == "fake":
        return FakeClient(replies=[])

    raise ValueError(f"Unknown LLM_PROVIDER: {provider!r}. Use 'ollama' or 'fake'.")