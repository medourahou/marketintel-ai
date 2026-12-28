"""Tool 1 — ``get_review_metrics``: exact review statistics from the warehouse.

The agent uses this tool for every question about counts, averages, shares,
trends or comparisons. The model only fills in **typed parameters**
(brands, years, grouping); this module builds the SQL itself from a fixed list
of allowed columns, so the model can never run arbitrary SQL.

Contract: ``docs/tools.md`` (Tool 1). Main rules implemented here:

* inputs are validated by Pydantic (types, ranges, allowed values);
* brand names are matched case-insensitively against the warehouse, with
  "did you mean" suggestions for unknown names;
* values are passed as query parameters, never pasted into SQL;
* the response always carries the filters used, the dataset version and notes.

Example::

    >>> from app.tools.metrics import get_review_metrics
    >>> result = get_review_metrics(brands=["Waterdrop", "Whirlpool"], year_from=2022, year_to=2022)
    >>> [(r.brand, r.n_reviews, r.pct_1_2_star) for r in result.rows]
"""

from __future__ import annotations


from datetime import date
from typing import Any, Literal
from app.tools.brands import resolve_brands
import duckdb
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.tools.db import fetch_all, get_connection, get_dataset_info
from app.tools.errors import InvalidParameterError, NoDataError

# ---------------------------------------------------------------------------
# Settings (see the design decisions D1-D3 in docs/tools.md)
# ---------------------------------------------------------------------------

TOOL_NAME = "get_review_metrics"
TOOL_DESCRIPTION = (
    "Computes exact review statistics from the database: number of reviews, average rating "
    "and share of 1-2 star reviews. Use it for every question about counts, averages, shares, "
    "trends or comparisons. Never calculate or estimate numbers yourself. Reviews are not "
    "sales: never present results as sales or market share."
)

MIN_YEAR, MAX_YEAR = 2000, 2023
DEFAULT_YEAR_FROM, DEFAULT_YEAR_TO = 2019, 2022  # D1: full years with the most data
LOW_SAMPLE_THRESHOLD = 30                        # D3: below this, flag the group
MAX_BRANDS = 10
MAX_ROWS = 200


GroupBy = Literal["brand", "brand_type", "year", "quarter"]
ProductScope = Literal["water_filters", "all"]

# The only SQL expressions a grouping can turn into. The model chooses a key,
# never the SQL text itself.
_GROUP_SQL: dict[str, str] = {
    "brand": "brand_family",
    "brand_type": "brand_type",
    "year": "year",
    "quarter": "quarter(review_date)",
}
_TIME_GROUPS = ("year", "quarter")


# ---------------------------------------------------------------------------
# Input and output models
# ---------------------------------------------------------------------------
class DatasetInfo(BaseModel):
    """Which data produced the numbers."""

    dataset: str
    category: str
    data_version: str
    first_review_date: date
    last_review_date: date

class MetricsRequest(BaseModel):
    """Inputs of ``get_review_metrics``. Its JSON schema is what the model sees."""

    model_config = ConfigDict(extra="forbid")  # unknown fields are an error, not ignored

    brands: list[str] | None = Field(
        default=None,
        max_length=MAX_BRANDS,
        description='Brand families to include, e.g. ["Waterdrop", "Whirlpool"]. Omit for all brands.',
    )
    product_scope: ProductScope = Field(
        default="water_filters",
        description='"water_filters" (default) or "all" appliance products.',
    )
    year_from: int = Field(
        default=DEFAULT_YEAR_FROM, ge=MIN_YEAR, le=MAX_YEAR, description="First year included."
    )
    year_to: int = Field(
        default=DEFAULT_YEAR_TO, ge=MIN_YEAR, le=MAX_YEAR, description="Last year included."
    )
    group_by: list[GroupBy] = Field(
        default_factory=lambda: ["brand"],
        min_length=1,
        max_length=2,
        description='How to split the results: "brand", "brand_type", "year" or "quarter" (max 2).',
    )

    @field_validator("brands")
    @classmethod
    def _clean_brands(cls, value: list[str] | None) -> list[str] | None:
        """Trim spaces, drop empty names and duplicates; an empty list means 'all brands'."""
        if value is None:
            return None
        cleaned: list[str] = []
        for name in value:
            name = name.strip()
            if len(name) > 100:
                raise ValueError("a brand name cannot be longer than 100 characters")
            if name and name.lower() not in (c.lower() for c in cleaned):
                cleaned.append(name)
        return cleaned or None

    @model_validator(mode="after")
    def _check_consistency(self) -> MetricsRequest:
        """Check rules that involve several fields at once."""
        if self.year_from > self.year_to:
            raise ValueError("year_from must not be after year_to")
        # A quarter number alone (1-4) is meaningless without its year.
        groups = list(dict.fromkeys(self.group_by))  # remove duplicates, keep order
        if "quarter" in groups and "year" not in groups:
            groups.insert(groups.index("quarter"), "year")
        self.group_by = groups
        return self


class MetricsRow(BaseModel):
    """One result group. Grouping fields that were not requested stay ``None``."""

    brand: str | None = None
    brand_type: str | None = None
    year: int | None = None
    quarter: int | None = None
    n_reviews: int
    avg_rating: float
    n_1_2_star: int
    pct_1_2_star: float
    low_sample: bool = Field(description=f"True if fewer than {LOW_SAMPLE_THRESHOLD} reviews.")





class MetricsResponse(BaseModel):
    """Output of ``get_review_metrics``."""

    rows: list[MetricsRow]
    filters_applied: dict[str, Any]
    data: DatasetInfo
    notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        """Compact dictionary for the agent (unrequested grouping fields removed)."""
        return self.model_dump(mode="json", exclude_none=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _build_query(request: MetricsRequest, brands: list[str] | None) -> tuple[str, list[Any]]:
    """Build the SQL text and its parameters.

    Only allowed column expressions from ``_GROUP_SQL`` are written into the
    SQL text; every user value goes into ``params``.
    """
    select_groups = [f"{_GROUP_SQL[g]} AS {g}" for g in request.group_by]

    where = ["year BETWEEN ? AND ?"]
    params: list[Any] = [request.year_from, request.year_to]
    if request.product_scope == "water_filters":
        where.append("is_water_filter")
    if brands:
        where.append(f"brand_family IN ({', '.join('?' for _ in brands)})")
        params.extend(brands)

    # Time groups are sorted chronologically; others by number of reviews.
    time_order = [g for g in request.group_by if g in _TIME_GROUPS]
    other_groups = [g for g in request.group_by if g not in _TIME_GROUPS]
    order_by = time_order + ["n_reviews DESC"] + other_groups

    sql = f"""
        SELECT
            {', '.join(select_groups)},
            COUNT(*)                                                         AS n_reviews,
            ROUND(AVG(rating), 2)                                            AS avg_rating,
            COUNT(*) FILTER (WHERE rating <= 2)                              AS n_1_2_star,
            ROUND(100.0 * COUNT(*) FILTER (WHERE rating <= 2) / COUNT(*), 1) AS pct_1_2_star
        FROM v_review_enriched
        WHERE {' AND '.join(where)}
        GROUP BY ALL
        ORDER BY {', '.join(order_by)}
        LIMIT {MAX_ROWS + 1}
    """
    return sql, params


def _parse_request(request: MetricsRequest | dict[str, Any] | None, kwargs: dict[str, Any]) -> MetricsRequest:
    """Accept a model, a dict (as sent by the agent) or keyword arguments."""
    if isinstance(request, MetricsRequest):
        return request
    try:
        return MetricsRequest.model_validate(request if request is not None else kwargs)
    except ValidationError as exc:
        problems = [
            {"field": ".".join(str(p) for p in err["loc"]) or "request", "problem": err["msg"]}
            for err in exc.errors()
        ]
        summary = "; ".join(f"{p['field']}: {p['problem']}" for p in problems)
        raise InvalidParameterError(f"Invalid input. {summary}", details={"problems": problems}) from exc


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------


def get_review_metrics(
    request: MetricsRequest | dict[str, Any] | None = None, **kwargs: Any
) -> MetricsResponse:
    """Compute review statistics for the given brands, years and grouping.

    Args:
        request: A :class:`MetricsRequest`, or a dict with the same fields
            (this is what the agent sends). Alternatively pass the fields as
            keyword arguments, e.g. ``get_review_metrics(brands=["GE"])``.

    Returns:
        A :class:`MetricsResponse` with ``rows``, ``filters_applied``,
        ``data`` (dataset version and date range) and ``notes``.

    Raises:
        InvalidParameterError: an input is invalid (wrong type, out of range...).
        UnknownBrandError: a brand is not in the warehouse (with suggestions).
        NoDataError: the filters are valid but match zero reviews.
        QueryTimeoutError: the query took too long.
    """
    req = _parse_request(request, kwargs)

    with get_connection() as con:
        brands = resolve_brands(con, req.brands) if req.brands else None
        sql, params = _build_query(req, brands)
        raw_rows = fetch_all(con, sql, params)
        data = DatasetInfo(**get_dataset_info(con))

    filters_applied = {
        "brands": brands or "all",
        "product_scope": req.product_scope,
        "year_from": req.year_from,
        "year_to": req.year_to,
        "group_by": req.group_by,
    }

    if not raw_rows:
        raise NoDataError(
            "No reviews match these filters. Try more years, product_scope='all' or other brands.",
            details={"filters_applied": filters_applied},
        )

    notes = ["Reviews measure customer opinion, not sales or market share."]
    if len(raw_rows) > MAX_ROWS:
        raw_rows = raw_rows[:MAX_ROWS]
        notes.append(f"Only the first {MAX_ROWS} groups are shown; narrow the filters.")
    if req.year_to >= data.last_review_date.year:
        notes.append(f"{data.last_review_date.year} is partial (data ends {data.last_review_date.isoformat()}).")

    rows = [MetricsRow(**r, low_sample=r["n_reviews"] < LOW_SAMPLE_THRESHOLD) for r in raw_rows]
    if any(r.low_sample for r in rows):
        notes.append(
            f"Some groups have fewer than {LOW_SAMPLE_THRESHOLD} reviews (low_sample=true); "
            "their numbers are unreliable."
        )

    return MetricsResponse(rows=rows, filters_applied=filters_applied, data=data, notes=notes)
