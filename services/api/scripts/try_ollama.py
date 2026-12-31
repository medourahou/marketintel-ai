"""Try OllamaClient with the real model: a plain question, then the real search tool."""

from app.adapter import OllamaClient
from app.tools.search import TOOL_DESCRIPTION, TOOL_NAME, SearchRequest

client = OllamaClient(model="qwen3:30b-a3b", timeout_seconds=120)

# Test 1: a plain question, no tools
reply = client.chat([{"role": "user", "content": "Say hello in one short sentence."}])
print("TEST 1")
print(reply)

# Test 2: the real description of search_reviews, built from your code
search_tool = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": SearchRequest.model_json_schema(),
}
reply = client.chat(
    [{"role": "user", "content": "Find reviews where Whirlpool water filters leak."}],
    tools=[search_tool],
)
print("\nTEST 2")
print(reply)

# Test 3: run the tool the model asked for, with the model's arguments
from app.tools.search import search_reviews

call = reply.tool_calls[0]
print("\nTEST 3: running", call.name, call.arguments)

result = search_reviews(**call.arguments)
print("total matches:", result.total_matches)
for x in result.results[:5]:
    print(round(x.score, 2), x.rating, x.brand, "|", x.title)