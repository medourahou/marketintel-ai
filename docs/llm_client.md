# LLM client (adapter) - design

## 1. Job
Send a conversation and a list of tool descriptions to an AI model, and return
either a text answer or tool calls, plus tokens and time taken.

It does NOT run tools, loop, read the database, keep the conversation, or check
who the user is. Those are the agent's and the API's jobs.

## 2. Interface
One method, the same for every client:

    reply = client.chat(messages, tools)

- `messages`: the whole conversation, oldest first (the model has no memory).
  Each message has a `role` (system, user, assistant, tool) and `content`.
  An assistant message can carry `tool_calls`; a tool message carries `tool_call_id`.
- `tools`: optional list of tools the model may ask for. Each tool has
  `name`, `description` and `parameters` (JSON Schema, generated from the tool's
  Pydantic request class, e.g. `SearchRequest.model_json_schema()`).

## 3. Output: LLMReply
| Field | Meaning |
| --- | --- |
| text | the answer, or None if the model asked for tools |
| thinking | the model's reasoning, or None (for logs, not shown to users) |
| tool_calls | list of ToolCall (id, name, arguments); empty if none |
| stop_reason | "end", "tool_call" or "max_tokens" |
| input_tokens, output_tokens | tokens sent and received (cost) |
| latency_ms | time for the call (speed) |
| model | which model answered |

## 4. Errors
All inherit from `LLMError`, so the agent can catch them with one line.

| Error | When | Retried? |
| --- | --- | --- |
| LLMTimeoutError | no answer within the timeout | yes |
| LLMRateLimitError | too many requests (HTTP 429) | yes |
| LLMUnavailableError | server not reachable, or server error (5xx) | yes |
| LLMRequestError | our request is wrong (4xx, e.g. bad model name) | no |
| LLMResponseError | the answer cannot be read (bad JSON, bad tool call) | no |

Retries: at most `max_retries` (default 2), waiting 1 s then 2 s (backoff).
Only temporary problems are retried; permanent ones fail at once.
A wrong tool name or bad tool values from the model are NOT adapter errors:
the agent handles them, and the tools reject bad values themselves.

## 5. Clients
- **OllamaClient**: local model on the lab GPU, through Ollama's HTTP API (`/api/chat`), using `httpx`.
- **FakeClient**: returns prepared replies in order and records every call. Used in tests.
- **BedrockClient**: later, when AWS access works.

`create_client()` builds the client chosen in the settings.

## 6. Settings
| Setting | Default | Meaning |
| --- | --- | --- |
| LLM_PROVIDER | ollama | ollama or fake |
| LLM_MODEL | qwen3:30b-a3b | model name |
| OLLAMA_URL | http://localhost:11434 | where Ollama runs |
| LLM_TIMEOUT_SECONDS | 120 | max wait per call |

They live in `app/llm_config.py`, not `app/config.py`, because `config.py`
requires `DATABASE_URL`. The adapter, scripts and tests must work without a database.

## 7. Tests (`tests/test_adapter.py`)
Without a model:
- parse a saved real Ollama answer (`tests/fixtures/ollama_tool_call.json`)
- parse a text answer
- build a request with tools
- FakeClient returns replies in order, then fails clearly
- unreachable server raises LLMUnavailableError
- create_client picks the right client from the settings

With the real model (skipped if Ollama is not running):
- the model asks for `search_reviews` with a query about leaks

## 8. Findings from testing
- **The model always thinks.** `qwen3:30b-a3b` on our server ignores `think: false`
  and `/no_think`. With `think: false` the reasoning leaked into the answer text.
  Without that flag, the reasoning comes in a separate `thinking` field, so `text`
  stays clean. Cost: about 150-450 extra output tokens per call.
- **Tool descriptions cost input tokens on every call:** 17 tokens for a plain
  question, 172 with a short tool description, 475 with the real `search_reviews`
  description.
- **Ollama sends no tool-call id**, so the client creates one (`call_xxxxxxxx`);
  each tool result must point to its call.
- **`done_reason` is "stop" even for tool calls**, so tool calls are detected by
  checking `tool_calls`, not `done_reason`.
- **Speed:** first call about 20-30 s (loading the 18 GB model into the GPU),
  then about 1.5-5 s per call, around 110 tokens per second.
- With the real description, the model also chose `product_scope` by itself, which
  shows that a precise description helps it pick good values.

## 9. Not now
- streaming (word by word): later, for the web app
- caching answers: later, with Redis
- user roles and permissions: handled by the API in Phase 2, not by the adapter
- Bedrock client: when AWS quotas are unlocked
- a non-thinking model: possible later, to cut tokens and time
