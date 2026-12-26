"""Pipeline execution audit logger, DQ scorecard persistence & volume anomaly detection."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from omnipulse.quality.contract_validator import ValidationReport
from omnipulse.warehouse import SQLWarehouse


def ensure_ops_tables(warehouse: SQLWarehouse) -> None:
    warehouse.execute(
        """
        CREATE TABLE IF NOT EXISTS ops_pipeline_runs (
            run_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            total_rows_in INTEGER NOT NULL,
            total_rows_quarantined INTEGER NOT NULL,
            gold_net_revenue_usd REAL NOT NULL,
            reconciliation_status TEXT NOT NULL,
            warehouse_backend TEXT NOT NULL,
            storage_format TEXT NOT NULL
        )
        """
    )
    warehouse.execute(
        """
        CREATE TABLE IF NOT EXISTS ops_dq_results (
            run_id TEXT NOT NULL,
            dataset TEXT NOT NULL,
            contract_version TEXT NOT NULL,
            rows_in INTEGER NOT NULL,
            rows_valid INTEGER NOT NULL,
            rows_quarantined INTEGER NOT NULL,
            duplicates_detected INTEGER NOT NULL,
            pass_rate_pct REAL NOT NULL,
            freshness_hours REAL NOT NULL,
            status TEXT NOT NULL,
            rule_failures_json TEXT NOT NULL,
            drift_columns_json TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        )
        """
    )


def record_pipeline_audit(
    warehouse: SQLWarehouse,
    run_id: str,
    mode: str,
    status: str,
    started_at: str,
    finished_at: str,
    duration_ms: int,
    dq_reports: Dict[str, ValidationReport],
    reconciliation: Dict[str, Any],
    storage_format: str,
    reports_dir: Path,
) -> Dict[str, Any]:
    ensure_ops_tables(warehouse)
    total_in = sum(r.rows_in for r in dq_reports.values())
    total_q = sum(r.rows_quarantined for r in dq_reports.values())

    warehouse.execute(
        """
        INSERT OR REPLACE INTO ops_pipeline_runs (
            run_id, mode, status, started_at, finished_at, duration_ms,
            total_rows_in, total_rows_quarantined, gold_net_revenue_usd,
            reconciliation_status, warehouse_backend, storage_format
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            mode,
            status,
            started_at,
            finished_at,
            duration_ms,
            total_in,
            total_q,
            float(reconciliation["gold_fact_orders_net_usd"]),
            reconciliation["status"],
            warehouse.backend,
            storage_format,
        ),
    )

    now_ts = datetime.now(timezone.utc).isoformat()
    for r in dq_reports.values():
        warehouse.execute(
            """
            INSERT INTO ops_dq_results (
                run_id, dataset, contract_version, rows_in, rows_valid,
                rows_quarantined, duplicates_detected, pass_rate_pct,
                freshness_hours, status, rule_failures_json, drift_columns_json, recorded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                r.dataset,
                r.contract_version,
                r.rows_in,
                r.rows_valid,
                r.rows_quarantined,
                r.duplicates_detected,
                r.pass_rate_pct,
                round(r.freshness_hours, 2),
                r.status,
                json.dumps(r.rule_failures),
                json.dumps(r.extra_columns_drift),
                now_ts,
            ),
        )

    scorecard = {
        "run_id": run_id,
        "generated_at": now_ts,
        "status": status,
        "overall_pass_rate_pct": round((total_in - total_q) / max(1, total_in) * 100.0, 2),
        "total_rows_in": total_in,
        "total_rows_quarantined": total_q,
        "reconciliation": reconciliation,
        "datasets": [r.to_dict() for r in dq_reports.values()],
    }
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "dq_scorecard.json").write_text(json.dumps(scorecard, indent=2), encoding="utf-8")
    return scorecard


def detect_volume_anomalies(warehouse: SQLWarehouse, z_threshold: float = 3.0) -> List[Dict[str, Any]]:
    """Checks daily order count z-score anomalies across the last 30 days."""
    if not warehouse.table_exists("mart_daily_executive_kpi"):
        return []
    df = warehouse.query_df(
        "SELECT metric_date, orders_count, net_revenue_usd FROM mart_daily_executive_kpi ORDER BY metric_date"
    )
    if len(df) < 14:
        return []
    mean_v = float(df["orders_count"].mean())
    std_v = float(df["orders_count"].std(ddof=0))
    if std_v <= 0 or math.isnan(std_v):
        return []
    anomalies = []
    for _, row in df.tail(30).iterrows():
        z = (float(row["orders_count"]) - mean_v) / std_v
        if abs(z) >= z_threshold:
            anomalies.append(
                {
                    "metric_date": str(row["metric_date"]),
                    "orders_count": int(row["orders_count"]),
                    "mean_orders": round(mean_v, 1),
                    "z_score": round(z, 2),
                }
            )
    return anomalies
