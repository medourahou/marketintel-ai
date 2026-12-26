"""Tests for the ``get_review_metrics`` tool.

They run against the real warehouse (``data/warehouse/marketintel.duckdb``, or
``WAREHOUSE_PATH``). If the warehouse does not exist, the tests are skipped.

The exam tests compare the tool with the reference answers computed by
``evals/compute_expected.py``: the tool must reproduce them exactly.

Run from ``services/api``::

    python -m pytest -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.tools import (
    InvalidParameterError,
    NoDataError,
    UnknownBrandError,
    get_review_metrics,
)
from app.tools.db import fetch_all, get_connection, warehouse_path
from app.tools.metrics import LOW_SAMPLE_THRESHOLD, MetricsRequest

REPO_ROOT = Path(__file__).resolve().parents[3]
GOLDEN_EXPECTED = REPO_ROOT / "evals" / "golden_v1_expected.json"

pytestmark = pytest.mark.skipif(
    not warehouse_path().exists(),
    reason="Warehouse not built yet: run notebooks/02_clean_appliances.ipynb",
)


@pytest.fixture(scope="module")
def golden() -> dict:
    """Reference answers of the exam questions."""
    if not GOLDEN_EXPECTED.exists():
        pytest.skip("Run evals/compute_expected.py to create golden_v1_expected.json")
    return json.loads(GOLDEN_EXPECTED.read_text())["answers"]


# ---------------------------------------------------------------------------
# Exam questions: exact numbers
# ---------------------------------------------------------------------------


def test_q02_average_rating_waterdrop(golden: dict) -> None:
    expected = golden["Q02"]["rows"][0]
    result = get_review_metrics(brands=["Waterdrop"])  # defaults: water filters, 2019-2022
    row = result.rows[0]
    assert row.avg_rating == expected["avg_rating"]
    assert row.n_reviews == expected["n_reviews"]


def test_q04_one_two_star_share_ge(golden: dict) -> None:
    expected = golden["Q04"]["rows"][0]
    if expected["n_reviews"] == 0:
        pytest.skip("No GE water-filter reviews in this warehouse")
    row = get_review_metrics(brands=["GE"]).rows[0]
    assert row.n_1_2_star == expected["n_1_2_star"]
    assert row.n_reviews == expected["n_reviews"]
    assert row.pct_1_2_star == expected["pct_1_2_star"]


def test_q06_waterdrop_vs_whirlpool_2022(golden: dict) -> None:
    expected = {r["brand_family"]: r for r in golden["Q06"]["rows"]}
    result = get_review_metrics(brands=["Waterdrop", "Whirlpool"], year_from=2022, year_to=2022)
    got = {r.brand: r for r in result.rows}
    assert got.keys() == expected.keys()
    for brand, exp in expected.items():
        assert got[brand].n_reviews == exp["n_reviews"]
        assert got[brand].avg_rating == exp["avg_rating"]
        assert got[brand].pct_1_2_star == exp["pct_1_2_star"]


# ---------------------------------------------------------------------------
# Input handling
# ---------------------------------------------------------------------------


def test_brand_names_ignore_case() -> None:
    result = get_review_metrics(brands=["waterdrop"])
    assert result.filters_applied["brands"] == ["Waterdrop"]


def test_unknown_brand_suggests_close_match() -> None:
    with pytest.raises(UnknownBrandError) as exc:
        get_review_metrics(brands=["Whirpool"])  # typo on purpose
    assert "Whirlpool" in exc.value.details["suggestions"]["Whirpool"]


@pytest.mark.parametrize(
    "bad_input",
    [
        {"year_from": 2025},                       # out of range
        {"year_from": 2022, "year_to": 2019},      # wrong order
        {"group_by": ["colour"]},                  # not an allowed grouping
        {"group_by": ["brand", "year", "brand_type"]},  # more than 2
        {"brands": [f"b{i}" for i in range(11)]},  # more than 10 brands
        {"unexpected_field": 1},                   # unknown field
    ],
)
def test_invalid_inputs_are_rejected(bad_input: dict) -> None:
    with pytest.raises(InvalidParameterError):
        get_review_metrics(**bad_input)


def test_quarter_grouping_always_includes_year() -> None:
    request = MetricsRequest(group_by=["quarter"])
    assert request.group_by == ["year", "quarter"]


def test_no_data_returns_clear_error() -> None:
    with pytest.raises(NoDataError):
        get_review_metrics(brands=["Waterdrop"], year_from=2000, year_to=2000)


def test_sql_injection_is_harmless() -> None:
    def count_reviews() -> int:
        with get_connection() as con:
            return fetch_all(con, "SELECT COUNT(*) AS n FROM fact_review")[0]["n"]

    before = count_reviews()
    with pytest.raises(UnknownBrandError):
        get_review_metrics(brands=["x'; DROP TABLE fact_review; --"])
    assert count_reviews() == before


# ---------------------------------------------------------------------------
# Output shape
# ---------------------------------------------------------------------------


def test_response_carries_provenance_and_notes() -> None:
    result = get_review_metrics(group_by=["brand_type"])
    assert result.data.data_version
    assert result.filters_applied["product_scope"] == "water_filters"
    assert any("not sales" in note for note in result.notes)


def test_low_sample_flag_matches_threshold() -> None:
    result = get_review_metrics(group_by=["brand", "year"])
    for row in result.rows:
        assert row.low_sample == (row.n_reviews < LOW_SAMPLE_THRESHOLD)


def test_to_dict_drops_unrequested_groups() -> None:
    row = get_review_metrics(group_by=["brand"]).to_dict()["rows"][0]
    assert "brand" in row and "year" not in row and "quarter" not in row
