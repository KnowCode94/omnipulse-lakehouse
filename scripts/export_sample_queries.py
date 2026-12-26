"""Executes key interview-grade SQL queries against the live OmniPulse SQL Warehouse."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from omnipulse.config import load_config
from omnipulse.warehouse import SQLWarehouse


def main() -> None:
    cfg = load_config()
    wh = SQLWarehouse(cfg.sqlite_path, cfg.duckdb_path, cfg.warehouse_backend)
    sql_path = ROOT / "sql" / "analytics" / "interview_sql_showcase.sql"
    raw = sql_path.read_text(encoding="utf-8")

    blocks = [b.strip() for b in raw.split(";") if b.strip() and "SELECT" in b.upper()]
    print(f"=== Running {len(blocks)} Interview SQL Queries on [{wh.backend}] ===\n")
    for idx, stmt in enumerate(blocks, 1):
        lines = [l for l in stmt.splitlines() if l.strip()]
        header = next((l for l in lines if l.startswith("-- Q")), f"-- Query {idx}")
        print(f"\n{header}")
        print("-" * 72)
        df = wh.query_df(stmt)
        print(df.head(8).to_string(index=False))
    wh.close()


if __name__ == "__main__":
    main()
