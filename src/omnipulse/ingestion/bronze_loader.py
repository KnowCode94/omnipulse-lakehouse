"""Bronze layer raw immutable loader with metadata lineage columns and snapshot manifests."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

from omnipulse.config import PipelineConfig
from omnipulse.storage import LakehouseStorage, compute_schema_hash


DATASET_SOURCES: List[Tuple[str, str, str, str | None]] = [
    ("orders", "orders.jsonl", "jsonl", "order_timestamp"),
    ("order_items", "order_items.csv", "csv", "updated_at"),
    ("customers", "customers.jsonl", "jsonl", "updated_at"),
    ("products", "products.csv", "csv", None),
    ("payments", "payments.jsonl", "jsonl", "payment_timestamp"),
    ("clickstream", "clickstream.jsonl", "jsonl", "event_timestamp"),
    ("fx_rates", "fx_rates.csv", "csv", None),
]


def _read_raw_file(path: Path, fmt: str) -> pd.DataFrame:
    if fmt == "jsonl":
        return pd.read_json(path, lines=True, dtype=False)
    return pd.read_csv(path, keep_default_na=True)


def load_bronze_layer(cfg: PipelineConfig, run_id: str) -> Dict[str, Any]:
    storage = LakehouseStorage(cfg.manifest_dir, cfg.preferred_format)
    ingested_at = datetime.now(timezone.utc).isoformat()
    results: Dict[str, Any] = {}

    for dataset, filename, fmt, partition_src_col in DATASET_SOURCES:
        t0 = time.perf_counter()
        src_path = cfg.landing_dir / filename
        if not src_path.exists():
            raise FileNotFoundError(f"Expected landing file not found: {src_path}")

        df = _read_raw_file(src_path, fmt)
        schema_hash = compute_schema_hash(df)

        # Bronze immutable metadata columns
        df["_ingested_at"] = ingested_at
        df["_run_id"] = run_id
        df["_source_file"] = filename
        df["_schema_hash"] = schema_hash

        # Derive Hive partition key safely even when raw timestamps are malformed
        if partition_src_col and partition_src_col in df.columns:
            parsed = pd.to_datetime(df[partition_src_col], errors="coerce")
            df["_ingest_dt"] = parsed.dt.strftime("%Y-%m-%d").fillna("invalid_dt")
            part_col: str | None = "_ingest_dt"
        else:
            part_col = None

        manifest = storage.write_partitioned(
            df=df,
            table_dir=cfg.bronze_dir / dataset,
            partition_col=part_col,
            run_id=run_id,
            layer="bronze",
            table_name=dataset,
            mode="overwrite",
        )
        duration_ms = int((time.perf_counter() - t0) * 1000)
        results[dataset] = {
            "df": df,
            "manifest": manifest,
            "duration_ms": duration_ms,
            "schema_hash": schema_hash,
            "rows_in": int(len(df)),
            "bytes_written": manifest["bytes_written"],
            "format": manifest["format"],
        }

    return results
