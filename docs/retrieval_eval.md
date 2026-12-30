# Retrieval evaluation: search_reviews (BM25)

Date: 2026-12-30. Method: top 5 results per query, default filters
(water filters, 2019-2022, all brands, all ratings), judged by hand.
"Relevant" = the review is really about the problem in the query.

| Query | Total matches | Relevant in top 5 | Notes |
| --- | --- | --- | --- |
| leak | 6,084 | 5/5 | all about leaking |
| bad taste | 27,229 | 5/5 | #4 is a 5★ review complaining about taste |
| does not fit | 37,131 | 1/5 | "not" removed as stopword; "does" stemmed to "doe" |
| filter light reset | 82,612 | 5/5 | finds the real issue: compatible filters can't reset the light |
| slow water flow | 53,249 | 5/5 | all relevant |

**Precision@5 (average): 21/25 = 0.84**

## What works
- Single-topic complaints (leak, taste, flow, reset light) are found very well.
- Stemming helps: "leak" also finds "leaked", "leaks", "leaking".
- Multi-word queries rank reviews that contain all the words first.

## What fails
- **Negation is lost.** "not" is a stopword, so "does not fit" is searched as
  "does fit". BM25 matches processed words, not meaning.
- **Stemming side effect.** "does" becomes "doe", so typos like "doe" and
  "doe snot fit" match, and happy 5★ reviews appear in the results.
- **`total_matches` is not a count of relevant reviews.** With OR, any review
  containing one word counts (82,612 for "filter light reset"). Use
  `get_review_metrics` for "how many" questions.
- **Short, repetitive reviews rank high** ("It leaked, and leaked, and leaked").
  Relevant, but not the most informative.
- **Star rating does not always match the text** (a 5★ review about bad taste).

## OR vs AND
- "filter light reset", all reviews (no filters): OR = 327,576 matches,
  AND = 408 matches.
- OR counts any review with one of the words ("filter" alone matches almost
  everything), so its total is meaningless for multi-word queries.
- AND is much stricter but can miss reviews that use other words
  ("indicator won't go off") and can return zero results.
- "does not fit" still fails with AND, because "not" is removed before matching.
- Decision: keep OR, because the ranking already puts reviews with all the words first and
  the model only reads the top results. Possible later: a `match_all`
  parameter so the caller can choose.

## Next improvement
- Add semantic search (embeddings) to understand meaning and negation.
- Combine it with BM25 (hybrid search), which keeps exact word matching
  (part numbers, brand names) while adding meaning.
- Re-run these same 5 queries afterwards to compare precision@5.
