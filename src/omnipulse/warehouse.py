"""Dual-backend SQL Warehouse adapter (DuckDB auto-detect with zero-install SQLite fallback)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, List, Optional

import pandas as pd


def has_duckdb() -> bool:
    try:
        import duckdb  # noqa: F401
        return True
    except ImportError:
        return False


class SQLWarehouse:
    def __init__(self, sqlite_path: Path, duckdb_path: Path, backend: str = "auto") -> None:
        self.sqlite_path = sqlite_path
        self.duckdb_path = duckdb_path
        if backend == "duckdb" or (backend == "auto" and has_duckdb()):
            self.backend = "duckdb"
            import duckdb

            self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn: Any = duckdb.connect(str(self.duckdb_path))
        else:
            self.backend = "sqlite"
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.sqlite_path))
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA journal_mode = WAL;")

    def write_dataframe(self, df: pd.DataFrame, table_name: str, if_exists: str = "replace") -> None:
        clean_df = df.copy()
        for col in clean_df.columns:
            if pd.api.types.is_datetime64_any_dtype(clean_df[col]):
                clean_df[col] = clean_df[col].dt.strftime("%Y-%m-%d %H:%M:%S").where(clean_df[col].notna(), None)
        if self.backend == "duckdb":
            self._conn.register("_tmp_df", clean_df)
            if if_exists == "replace":
                self._conn.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM _tmp_df")
            else:
                exists = self._table_exists(table_name)
                if not exists:
                    self._conn.execute(f"CREATE TABLE {table_name} AS SELECT * FROM _tmp_df")
                else:
                    self._conn.execute(f"INSERT INTO {table_name} SELECT * FROM _tmp_df")
            self._conn.unregister("_tmp_df")
        else:
            clean_df.to_sql(table_name, self._conn, if_exists=if_exists, index=False)
            self._conn.commit()

    def _table_exists(self, table_name: str) -> bool:
        if self.backend == "duckdb":
            res = self._conn.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?", [table_name]
            ).fetchone()
            return bool(res and res[0] > 0)
        res = self._conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
        ).fetchone()
        return bool(res and res[0] > 0)

    def table_exists(self, table_name: str) -> bool:
        return self._table_exists(table_name)

    def execute(self, sql: str, params: Optional[tuple] = None) -> None:
        if params:
            self._conn.execute(sql, list(params) if self.backend == "duckdb" else params)
        else:
            self._conn.execute(sql)
        if self.backend == "sqlite":
            self._conn.commit()

    def executescript(self, sql: str) -> None:
        if self.backend == "duckdb":
            for stmt in sql.split(";"):
                s = stmt.strip()
                if s:
                    self._conn.execute(s)
        else:
            self._conn.executescript(sql)
            self._conn.commit()

    def query_df(self, sql: str) -> pd.DataFrame:
        return pd.read_sql_query(sql, self._conn)

    def list_tables(self) -> List[str]:
        if self.backend == "duckdb":
            df = self.query_df(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='main' ORDER BY table_name"
            )
            return df["table_name"].tolist()
        df = self.query_df("SELECT name FROM sqlite_master WHERE type IN ('table', 'view') ORDER BY name")
        return df["name"].tolist()

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
