"""Brand-name resolution shared by all tools.

Maps the brand names sent by the agent to their official spelling in the
warehouse (``dim_product.brand_family``), ignoring case, and suggests close
matches for unknown names ("Whirpool" -> "Whirlpool").
"""

from __future__ import annotations

import difflib

import duckdb

from app.tools.db import fetch_all
from app.tools.errors import UnknownBrandError

MAX_SUGGESTIONS = 3
SUGGESTION_CUTOFF = 0.75  # 0-1 similarity; higher means stricter suggestions


def resolve_brands(con: duckdb.DuckDBPyConnection, requested: list[str]) -> list[str]:
    """Map user brand names to their official spelling in the warehouse.

    Matching ignores case ("waterdrop" -> "Waterdrop"). Unknown names raise
    :class:`UnknownBrandError` with close matches as suggestions.
    """
    known = [
        row["brand_family"]
        for row in fetch_all(
            con, "SELECT DISTINCT brand_family FROM dim_product WHERE brand_family IS NOT NULL"
        )
    ]
    by_lower = {name.lower(): name for name in known}

    resolved: list[str] = []
    unknown: list[str] = []
    suggestions: dict[str, list[str]] = {}
    for name in requested:
        match = by_lower.get(name.lower())
        if match:
            resolved.append(match)
        else:
            unknown.append(name)
            close = difflib.get_close_matches(
                name.lower(), by_lower.keys(), n=MAX_SUGGESTIONS, cutoff=SUGGESTION_CUTOFF
            )
            suggestions[name] = [by_lower[c] for c in close]

    if unknown:
        hint = "; ".join(
            f"{name!r}: did you mean {', '.join(s)}?" if s else f"{name!r}: no similar brand"
            for name, s in suggestions.items()
        )
        raise UnknownBrandError(
            f"Unknown brand(s). {hint}",
            details={"unknown": unknown, "suggestions": suggestions},
        )
    return list(dict.fromkeys(resolved))  # remove duplicates, keep order