"""Tests for the search_reviews tool.

Group A: request checks and pure helpers (no database needed).
Group B: real searches on the warehouse (skipped if it is missing).
"""

from __future__ import annotations

import pytest
from app.tools.db import fetch_all, get_connection, warehouse_path

from app.tools.errors import InvalidParameterError,UnknownBrandError
from app.tools.search import (
    DEFAULT_PRODUCT_SCOPE,
    ELLIPSIS,
    MAX_TEXT_LENGTH,
    SearchRequest,
    _truncate_text,
    search_reviews,
)


# ---------------------------------------------------------------------------
# Group A: no database needed
# ---------------------------------------------------------------------------


def test_defaults_are_applied() -> None:
    req = SearchRequest(query="leak")

    assert req.year_from == 2019
    assert req.year_to == 2022
    assert req.limit == 10
    assert req.product_scope == DEFAULT_PRODUCT_SCOPE
    assert req.brands is None
    assert req.ratings is None


@pytest.mark.parametrize(
    "bad_input",
    [
        {"query": "  x "},                                  # too short after strip
        {"query": "leak", "limit": 25},                     # limit above 20
        {"query": "leak", "ratings": [6]},                  # rating outside 1-5
        {"query": "leak", "year_from": 2022, "year_to": 2019},  # years reversed
        {"query": "leak", "colour": "red"},                 # unknown field
    ],
)
def test_invalid_requests_are_rejected(bad_input: dict) -> None:
    # The check happens before the database is opened, so no warehouse is needed.
    with pytest.raises(InvalidParameterError):
        search_reviews(**bad_input)


def test_brands_are_cleaned() -> None:
    req = SearchRequest(
        query="leak",
        brands=["  Lifetime   Appliance Parts ", "Lifetime Appliance Parts"],
    )

    assert req.brands == ["Lifetime Appliance Parts"]


def test_truncate_short_text_unchanged() -> None:
    text = "Works great."

    result, truncated = _truncate_text(text)

    assert result == text
    assert truncated is False


def test_truncate_long_text() -> None:
    text = "a" * (MAX_TEXT_LENGTH + 100)

    result, truncated = _truncate_text(text)

    assert truncated is True
    assert result.endswith(ELLIPSIS)
    assert len(result) <= MAX_TEXT_LENGTH + len(ELLIPSIS)

# ---------------------------------------------------------------------------
# Group B: real searches on the warehouse
# ---------------------------------------------------------------------------

requires_warehouse = pytest.mark.skipif(
    not warehouse_path().exists(),
    reason="Warehouse not built: run notebooks/02_clean_appliances.ipynb",
)


def _count_reviews() -> int:
    """Number of rows in fact_review (used to prove nothing was changed)."""
    with get_connection() as con:
        return fetch_all(con, "SELECT COUNT(*) AS n FROM fact_review")[0]["n"]


@requires_warehouse
def test_results_respect_filters() -> None:
    r = search_reviews(query="leak", brands=["Whirlpool"], ratings=[1, 2])

    assert r.results, "expected at least one result"
    assert all(x.brand == "Whirlpool" for x in r.results)
    assert all(x.rating in (1, 2) for x in r.results)
    assert all(2019 <= x.review_date.year <= 2022 for x in r.results)


@requires_warehouse
def test_results_contain_the_word() -> None:
    r = search_reviews(query="leak", limit=20)

    assert r.results
    for x in r.results:
        if x.text_truncated:
            continue  # the word may be in the part that was cut off
        content = f"{x.title or ''} {x.text or ''}".lower()
        assert "leak" in content, f"'leak' not found in review {x.review_id}"


@requires_warehouse
def test_results_sorted_by_score() -> None:
    r = search_reviews(query="leak", limit=20)
    scores = [x.score for x in r.results]

    assert scores
    assert all(a >= b for a, b in zip(scores, scores[1:]))


@requires_warehouse
def test_limit_is_respected() -> None:
    r = search_reviews(query="leak", limit=3)

    assert 0 < len(r.results) <= 3
    assert r.total_matches >= len(r.results)


@requires_warehouse
def test_no_match_returns_empty_with_hint() -> None:
    r = search_reviews(query="zzzqqq")

    assert r.results == []
    assert r.total_matches == 0
    assert any("No review matched" in note for note in r.notes)


@requires_warehouse
def test_unknown_brand_suggests_close_match() -> None:
    with pytest.raises(UnknownBrandError) as exc:
        search_reviews(query="leak", brands=["Whirlpoool"])  # typo on purpose

    assert "Whirlpool" in exc.value.details["suggestions"]["Whirlpoool"]


@requires_warehouse
def test_sql_injection_is_harmless() -> None:
    before = _count_reviews()

    search_reviews(query="leak'; DROP TABLE fact_review; --")

    assert _count_reviews() == before