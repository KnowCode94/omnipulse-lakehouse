"""Hive-partitioned Lakehouse storage abstraction with snapshot manifests (ACID-style log).

Automatically writes Apache Parquet when `pyarrow` is installed, and falls back
gracefully to gzipped JSONL (`part-0000.jsonl.gz`) with schema sidecars so the
project runs cleanly with zero external C-library dependencies.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd


def has_pyarrow() -> bool:
    try:
        import pyarrow  # noqa: F401
        return True
    except ImportError:
        return False


def compute_schema_hash(df: pd.DataFrame) -> str:
    schema_sig = "|".join(f"{col}:{str(dtype)}" for col, dtype in sorted((c, df[c].dtype) for c in df.columns))
    return hashlib.sha256(schema_sig.encode("utf-8")).hexdigest()[:16]


class LakehouseStorage:
    def __init__(self, manifest_dir: Path, preferred_format: str = "auto") -> None:
        self.manifest_dir = manifest_dir
        self.manifest_dir.mkdir(parents=True, exist_ok=True)
        if preferred_format == "parquet":
            self.fmt = "parquet"
        elif preferred_format == "jsonl":
            self.fmt = "jsonl.gz"
        else:
            self.fmt = "parquet" if has_pyarrow() else "jsonl.gz"

    def write_partitioned(
        self,
        df: pd.DataFrame,
        table_dir: Path,
        partition_col: Optional[str],
        run_id: str,
        layer: str,
        table_name: str,
        mode: str = "overwrite",
    ) -> Dict[str, Any]:
        table_dir.mkdir(parents=True, exist_ok=True)
        total_bytes = 0
        partitions_written: List[str] = []

        if partition_col and partition_col in df.columns and len(df) > 0:
            for part_val, part_df in df.groupby(partition_col, dropna=False):
                safe_val = "unknown" if pd.isna(part_val) else str(part_val)[:10]
                part_path = table_dir / f"dt={safe_val}"
                part_path.mkdir(parents=True, exist_ok=True)
                file_name = (
                    f"part-{run_id[:8]}.parquet" if self.fmt == "parquet" else f"part-{run_id[:8]}.jsonl.gz"
                )
                if mode == "overwrite":
                    for old_file in part_path.glob("part-*"):
                        old_file.unlink()
                out_file = part_path / file_name
                total_bytes += self._write_file(part_df, out_file)
                partitions_written.append(f"dt={safe_val}")
        else:
            part_path = table_dir / "all"
            part_path.mkdir(parents=True, exist_ok=True)
            if mode == "overwrite":
                for old_file in part_path.glob("part-*"):
                    old_file.unlink()
            file_name = f"part-{run_id[:8]}.parquet" if self.fmt == "parquet" else f"part-{run_id[:8]}.jsonl.gz"
            out_file = part_path / file_name
            total_bytes += self._write_file(df, out_file)
            partitions_written.append("all")

        manifest_entry = {
            "snapshot_id": f"{run_id[:8]}-{layer}-{table_name}",
            "committed_at": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "layer": layer,
            "table": table_name,
            "format": self.fmt,
            "mode": mode,
            "row_count": int(len(df)),
            "bytes_written": int(total_bytes),
            "partition_count": len(partitions_written),
            "partitions": sorted(partitions_written)[:20],
            "schema_hash": compute_schema_hash(df),
            "columns": {c: str(df[c].dtype) for c in df.columns},
        }
        self._append_manifest(layer, table_name, manifest_entry)
        return manifest_entry

    def _write_file(self, df: pd.DataFrame, out_file: Path) -> int:
        if self.fmt == "parquet":
            df.to_parquet(out_file, index=False, engine="pyarrow")
        else:
            df.to_json(out_file, orient="records", lines=True, compression="gzip", date_format="iso")
        return int(out_file.stat().st_size)

    def _append_manifest(self, layer: str, table_name: str, entry: Dict[str, Any]) -> None:
        log_file = self.manifest_dir / f"{layer}__{table_name}_log.jsonl"
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")

    def read_table(self, table_dir: Path) -> Tuple[pd.DataFrame, str]:
        if not table_dir.exists():
            return pd.DataFrame(), self.fmt
        parquet_files = sorted(table_dir.rglob("*.parquet"))
        if parquet_files:
            frames = [pd.read_parquet(f) for f in parquet_files]
            return pd.concat(frames, ignore_index=True), "parquet"
        jsonl_files = sorted(table_dir.rglob("*.jsonl.gz"))
        if jsonl_files:
            frames = [pd.read_json(f, orient="records", lines=True, compression="gzip") for f in jsonl_files]
            return pd.concat(frames, ignore_index=True), "jsonl.gz"
        return pd.DataFrame(), self.fmt

    def list_snapshots(self, layer: str, table_name: str) -> List[Dict[str, Any]]:
        log_file = self.manifest_dir / f"{layer}__{table_name}_log.jsonl"
        if not log_file.exists():
            return []
        with open(log_file, "r", encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
