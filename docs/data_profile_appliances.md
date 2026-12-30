# Data profile — Amazon Reviews 2023, Appliances

**Dataset:** Amazon Reviews 2023 (McAuley Lab, UC San Diego), category `Appliances`
**Source:** https://amazon-reviews-2023.github.io/
**Cleaning version:** `v1` (notebook `notebooks/02_clean_appliances.ipynb`)
**Profiled and built:** 2026-12-17

> Everything in this report is measured on the raw and cleaned files, not estimated.
> The data is **historical** (it ends in September 2023) and covers **reviews, not sales**.

---

## 1. Raw files

| File | Rows | SHA-256 |
| --- | --- | --- |
| `Appliances.jsonl.gz` (reviews) | 2,128,605 | `150f209befceaa6f837abc997065b2d251034bbbda19bebc4ad56dac779730c2` |
| `meta_Appliances.jsonl.gz` (products) | 94,327 | `5a94cffb9ec3be23e42b99643fcab5f48160b3c7a53835451c4457aadcdf9365` |

Raw files are stored unchanged in `data/raw/` and verified against `MANIFEST.sha256` at every cleaning run.

## 2. Key facts

| Topic | Finding | Decision |
| --- | --- | --- |
| Join key | 100% of reviews match a product on `parent_asin` | Join on `parent_asin`; keep a check that fails if a review has no product |
| Time unit | `timestamp` is in **milliseconds** | Convert with `epoch_ms`; add `review_date`, `year`, `month` |
| Date range | 2000-10-23 → 2023-09-12 | Default analysis window: full years 2019–2022; flag 2023 as partial |
| Ratings | J-shaped (see §4) | Use **1–2★ share** next to average rating; averages all sit near 4.2–4.5 |
| Empty review text | 2,065 reviews (0.1%) | Keep for star metrics, `has_text = false`, exclude from search |
| Duplicates | 19,143 groups, 22,657 extra rows (~1.1%) | Keep one row per `review_id` (user + product + time + text) |
| Verified purchase | 95.8% | Not useful as a filter; kept as an attribute only |
| Text length | median 88 chars · p90 387 · p99 1,258 | Reviews are short: **no chunking** needed for search |
| Price | missing on 47,601 products (~50%) | Kept as `price_at_crawl`, **not used in analysis** |
| Store | missing on 916 products | Last fallback for brand only |
| `details.Brand` | missing on 54,743 products (58%) | Brand rule with fallbacks (see §6) |

## 3. Reviews per year

| Year | Reviews | Year | Reviews |
| --- | --- | --- | --- |
| 2000–2009 | 3,330 | 2017 | 169,794 |
| 2010 | 3,538 | 2018 | 189,597 |
| 2011 | 7,634 | 2019 | 260,964 |
| 2012 | 15,217 | 2020 | 311,267 |
| 2013 | 43,615 | 2021 | 345,122 |
| 2014 | 77,338 | 2022 | 299,491 |
| 2015 | 122,706 | 2023 (partial, to Sep 12) | 125,093 |
| 2016 | 153,899 | | |

Very little data exists before 2012. Yearly comparisons should use 2014 or later; 2023 must always be labelled partial.

## 4. Rating distribution

| Rating | Reviews | Share |
| --- | --- | --- |
| 1★ | 250,453 | 11.8% |
| 2★ | 79,664 | 3.7% |
| 3★ | 104,047 | 4.9% |
| 4★ | 208,216 | 9.8% |
| 5★ | 1,486,225 | 69.8% |

1–2★ share across the category: **15.5%**.

## 5. Product mix

| Sub-category (2nd level) | Products |
| --- | --- |
| Parts & Accessories | 71,321 (76%) |
| Refrigerators, Freezers & Ice Makers | 5,354 |
| Coffee & Espresso Machine Parts & Accessories | 5,275 |
| Ranges, Ovens & Cooktops | 4,970 |
| No category | 3,285 |
| Laundry Appliances | 2,882 |
| Dishwashers | 812 |
| Other | 428 |

**This category is mostly replacement parts, filters and accessories, not full appliances.** The use case was adjusted accordingly (see `docs/customer_brief.md`): the competitor story is **original (OEM) vs compatible (aftermarket) refrigerator water filters**.

## 6. Brand rules

`store` and the real brand often differ. Example: a dryer drum slide with `store = GE` and `Manufacturer = RPI` is an RPI part that *fits* GE dryers.

**Rule (first non-empty value wins):** `details.Brand` → `details.Brand Name` → `details.Manufacturer` → `store` → `unknown`.
Placeholder values (Generic, Unbranded, N/A…) count as empty. Spellings are grouped by a normalised `brand_key` (`FRIGIDAIRE` = `Frigidaire`, `K&J` = `K & J`).

| Brand source used | Products | Share |
| --- | --- | --- |
| details.Brand | 39,311 | 41.7% |
| details.Manufacturer | 35,565 | 37.7% |
| details.Brand Name | 10,817 | 11.5% |
| store | 7,201 | 7.6% |
| none | 1,433 | 1.5% |

Brand **families** (e.g. EveryDrop → Whirlpool) and **type** (OEM / aftermarket) come from the hand-maintained `data/reference/brand_mapping.csv`.

**Open check:** "Best" and "Everyday" look like generic words rather than brands; confirm from product titles and add them to the placeholder list if so.

## 7. Cleaning result (v1)

| Step | Rows |
| --- | --- |
| Raw reviews | 2,128,605 |
| Rejected (quarantine) | 0 |
| Duplicates removed | 22,657 |
| **Clean reviews** | **2,105,948** |
| Products (raw = clean) | 94,327 |

Reconciliation: 2,105,948 + 22,657 + 0 = 2,128,605 ✅ (enforced by a quality check in the notebook).

Outputs: curated Parquet in `data/curated/amazon_reviews_2023/v1/Appliances/` (reviews partitioned by year), warehouse `data/warehouse/marketintel.duckdb` with `fact_review`, `dim_product`, `v_review_enriched`, `dataset_info`.

## 8. Finding: original vs compatible water filters (2019–2022)

| Brand family | Type | Reviews | Avg rating | 1–2★ share |
| --- | --- | --- | --- | --- |
| Waterdrop | aftermarket | 26,060 | 4.55 | 8.8% |
| ICEPURE | aftermarket | 12,905 | 4.41 | 12.1% |
| PureLine | aftermarket | 11,409 | 4.45 | 11.4% |
| Whirlpool | OEM | 10,704 | 4.05 | 20.5% |
| AQUA CREST | aftermarket | 10,261 | 4.51 | 9.9% |
| Waterspecialist | aftermarket | 7,540 | 4.58 | 8.2% |
| FilterLogic | aftermarket | 7,281 | 4.59 | 8.0% |
| Frigidaire | OEM | 7,218 | 4.15 | 18.6% |
| GLACIER FRESH | aftermarket | 7,021 | 4.35 | 14.0% |
| K&J | aftermarket | 6,303 | 4.76 | 4.1% |
| GE | OEM | 5,594 | 3.83 | 25.8% |
| PUREPLUS | aftermarket | 4,939 | 4.49 | 10.0% |
| Samsung | OEM | 4,317 | 4.05 | 21.3% |
| Refresh | aftermarket | 4,033 | 4.52 | 9.7% |
| Mist | aftermarket | 3,240 | 4.48 | 10.6% |

**Observation:** original-brand filters receive **about 19–26% of 1–2★ reviews**, compatible brands **about 4–14%**.

**Caveats (must be stated whenever this is reported):**
- **Not a quality verdict.** Reviews reflect expectations: a $50 original filter that disappoints may be judged more harshly than a $15 copy.
- **Review integrity.** Some low-cost brands may benefit from incentivised or fake reviews; K&J's 4.76 average is unusually high and should be investigated.
- **Listing structure.** Reviews are grouped by `parent_asin`; one listing may mix several filter models or variants.
- **Scope of "water filter".** `is_water_filter` uses the category *Water Filters* or "water filter" in the title; it may include non-refrigerator filters (pitchers, faucets). Refine before final conclusions.
- **Reviews are not sales.** Nothing here says which brand sells more.

## 9. Limitations

- Historical data only (to 2023-09-12); no statement about the current market.
- Review volume ≠ sales or market share.
- Brand mapping is manual and covers the main brands only; unmapped brands are `unclassified`.
- Dataset licence/terms to be confirmed before public redistribution; raw data is never committed to Git.
- Known limitation: some sellers put an OEM name in the brand field while the title
  says "aftermarket", "fits" or "made for". Brand type is therefore approximate;
  a later step could flag such titles.

## Brand misspellings (found by search tests)

- The unknown-brand suggestions in `test_search.py` revealed misspelled OEM brands
  in the product data (e.g. Whirloool, Whrilpool, Frigidare, Elcectrolux).
  They are now mapped in `data/reference/brand_mapping.csv`.
- **Not mapped on purpose:** "Fits Frigidaire" describes a *compatible* part made by
  another company. Mapping it to Frigidaire would put aftermarket reviews into OEM numbers.
- Not mapped because unclear: "Kenmore GE", "Ken-or". "Maya" is not Maytag.
- Rule: map a name only when it is clearly the same company. A missing mapping loses
  a few reviews; a wrong one corrupts the comparison.
