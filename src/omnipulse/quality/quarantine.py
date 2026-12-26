"""Quarantine / Dead-Letter Queue (DLQ) router for bad records with structured failure taxonomy."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


def write_quarantine_records(
    bad_df: pd.DataFrame,
    dataset: str,
    quarantine_dir: Path,
    run_id: str,
    reasons: List[str],
) -> Dict[str, Any]:
    out_dir = quarantine_dir / dataset
    out_dir.mkdir(parents=True, exist_ok=True)
    if bad_df.empty:
        return {"dataset": dataset, "quarantined_rows": 0, "file": None, "reason_counts": {}}

    ts = datetime.now(timezone.utc).isoformat()
    out_file = out_dir / f"quarantine_{run_id[:8]}.jsonl"
    reason_counts: Dict[str, int] = {}

    records = bad_df.to_dict(orient="records")
    with open(out_file, "w", encoding="utf-8") as fh:
        for rec, reason in zip(records, reasons):
            for r in reason.split(";"):
                code = r.split(":")[0].strip()
                if code:
                    reason_counts[code] = reason_counts.get(code, 0) + 1
            payload = {
                "quarantined_at": ts,
                "run_id": run_id,
                "dataset": dataset,
                "error_reason": reason,
                "raw_payload": {k: (None if pd.isna(v) else v) for k, v in rec.items()},
            }
            fh.write(json.dumps(payload, default=str) + "\n")

    return {
        "dataset": dataset,
        "quarantined_rows": int(len(bad_df)),
        "file": str(out_file),
        "reason_counts": reason_counts,
    }
