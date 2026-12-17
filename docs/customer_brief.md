# Customer brief — MarketIntel AI (v2)

**Status:** v2, updated after data profiling (2026-12-17). Replaces the v1 "blenders" scenario, which the Appliances data does not support (76% of products are parts and accessories; blenders are not in this category).

## The customer

**HomeCore Filters** (fictional) makes **compatible refrigerator water filters**: cheaper replacements for the filters sold by the refrigerator makers. It competes on two fronts:

| Competitor group | Brands in the data | What HomeCore wants to know |
| --- | --- | --- |
| **Original makers (OEM)** | Whirlpool (incl. EveryDrop), GE, Samsung, Frigidaire, LG | Why do customers leave them? What do they complain about? |
| **Other compatible brands** | Waterdrop, ICEPURE, PureLine, AQUA CREST, FilterLogic, Waterspecialist, GLACIER FRESH | Who is rated best, and what problems hurt them? |

## The problem today

- The product team reads reviews by hand on Amazon and copies quotes into slides; it takes about **2 days** per competitor question and cannot be reproduced.
- Numbers (average rating, share of 1–2★ reviews) are calculated in spreadsheets with inconsistent filters.
- Recurring problems (leaks, bad taste, filters that do not fit, counterfeit "genuine" filters) are noticed late and rarely turned into tracked actions.

## What MarketIntel AI does for them

Ask a question in plain language, get **verified numbers from SQL** plus **real reviews as proof**, then export a report or create an approved ticket.

**Example**
> **Q:** Compare Waterdrop and Whirlpool water filters in 2022.
> **A:** A table with reviews, average rating and 1–2★ share for each brand (computed in SQL), the top complaint themes with cited review IDs, the date range and data version used, and the caveat that reviews are not sales.

## Success metrics (targets)

| Metric | Target | Measured how |
| --- | --- | --- |
| Time to answer a competitor question | < 30 min (from ~2 days) | Timed pilot tasks |
| Correct answers on the exam set | ≥ 85% | `evals/golden_v1.yaml` runs |
| Claims backed by a metric or cited review | ≥ 95% | Citation checker |
| Invented numbers | 0 | Unsupported questions in the exam set |
| Cost per answered question | < $0.05 (to validate) | Bedrock token logs |

## Users

| Persona | Role | Typical question | App role |
| --- | --- | --- | --- |
| Sara | Product Manager | "What are the top complaints about Samsung filters, and how common is each?" | analyst |
| Karim | Market Analyst | "Rank compatible filter brands by 1–2★ share in 2022." | analyst |
| Lea | Quality / Support Lead | "Are leak complaints rising for our competitors? Create a ticket for our design team." | approver |

## Scope

**In scope**
- Amazon Reviews 2023, category Appliances, products flagged `is_water_filter`
- Default period: full years **2019–2022**; 2023 shown as partial (data ends 2023-09-12)
- Brand comparison, complaint investigation with citations, reports, approved tickets to a sandbox or mock system

**Out of scope**
- Sales, market share, prices or current market conditions
- Real HomeCore internal data
- Any commercial use of the dataset

## Known data caveats (shown to users when relevant)

- Reviews measure customer opinion, not sales or quality tests.
- Some brands may have incentivised or fake reviews.
- Review counts depend on how Amazon groups product variants.
- "Water filter" detection uses category and title; a few non-refrigerator filters may be included.
