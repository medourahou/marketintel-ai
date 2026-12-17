"""Compute the reference answers of the golden exam set from the DuckDB warehouse.

Usage (from the project root, with the data environment active):
    python evals/compute_expected.py

Reads   evals/golden_v1.yaml
Writes  evals/golden_v1_expected.json  (reference answers for every question that has `sql`)

The warehouse is opened read-only, so this script can never change the data.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "evals" / "golden_v1.yaml"
OUTPUT = ROOT / "evals" / "golden_v1_expected.json"


def to_jsonable(value):
    """Convert DuckDB values (dates, decimals) into JSON-friendly ones."""
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, float) and math.isnan(value):
        return None  # e.g. a percentage over zero reviews
    if hasattr(value, "is_integer") or isinstance(value, (int, str, bool)) or value is None:
        return value
    return str(value)


def run_query(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    cursor = con.execute(sql)
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    return [{c: to_jsonable(v) for c, v in zip(columns, row)} for row in rows]


def main() -> int:
    spec = yaml.safe_load(GOLDEN.read_text())
    warehouse = ROOT / spec["warehouse"]
    if not warehouse.exists():
        print(f"Warehouse not found: {warehouse}. Run notebooks/02_clean_appliances.ipynb first.")
        return 1

    con = duckdb.connect(str(warehouse), read_only=True)
    info = run_query(con, "SELECT * FROM dataset_info")[0]

    results, failures = {}, []
    for q in spec["questions"]:
        if "sql" not in q:
            continue
        try:
            results[q["id"]] = {"question": q["question"], "rows": run_query(con, q["sql"])}
            print(f"{q['id']}: OK ({len(results[q['id']]['rows'])} rows)")
        except Exception as exc:  # report every broken query, not just the first
            failures.append(q["id"])
            print(f"{q['id']}: FAILED -> {exc}")
    con.close()

    OUTPUT.write_text(json.dumps(
        {"golden_version": spec["version"], "dataset_info": info, "answers": results},
        indent=2, default=str,
    ))
    print(f"\nWrote {OUTPUT.relative_to(ROOT)} ({len(results)} answers)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
