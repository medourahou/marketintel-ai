"""Print the top results for a few test queries, to judge relevance by hand."""

from app.tools.search import search_reviews

QUERIES = [
    "leak",
    "bad taste",
    "does not fit",
    "filter light reset",
    "slow water flow",
]

for query in QUERIES:
    r = search_reviews(query=query, limit=5)
    print(f"\n=== {query!r}  (total matches: {r.total_matches})")
    for i, x in enumerate(r.results, start=1):
        print(f"{i}. [{x.score:.2f}] {x.rating}★ {x.brand} | {x.title}")
        print(f"   {x.text[:150]}")