"""End-to-end CLI orchestrator for OmniPulse Lakehouse."""

from __future__ import annotations

import argparse
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from omnipulse.config import PipelineConfig, load_config
from omnipulse.governance.catalog import generate_data_catalog
from omnipulse.governance.gdpr_forget import forget_customer
from omnipulse.governance.lineage import export_lineage
from omnipulse.ingestion.bronze_loader import load_bronze_layer
from omnipulse.ingestion.data_generator import append_incremental_batch, generate_full_dataset
from omnipulse.logger import get_logger, log_event
from omnipulse.observability.alerting import build_slack_alert_payload, emit_alert
from omnipulse.observability.audit import detect_volume_anomalies, record_pipeline_audit
from omnipulse.transformation.gold_mart_builder import run_gold_layer
from omnipulse.transformation.silver_transformer import run_silver_layer
from omnipulse.visualization.dashboard_generator import generate_html_dashboard
from omnipulse.warehouse import SQLWarehouse


def run_full_pipeline(
    cfg: PipelineConfig,
    skip_generate: bool = False,
    mode: str = "full",
) -> Dict[str, Any]:
    run_id = uuid.uuid4().hex
    started_at = datetime.now(timezone.utc).isoformat()
    t0 = time.perf_counter()
    logger = get_logger("pipeline", run_id, cfg.logs_dir)
    log_event(logger, "Starting OmniPulse Lakehouse pipeline", mode=mode, skip_generate=skip_generate)

    warehouse = SQLWarehouse(cfg.sqlite_path, cfg.duckdb_path, cfg.warehouse_backend)
    try:
        gen_counts: Dict[str, int] = {}
        if not skip_generate:
            g = cfg.generator
            gen_counts = generate_full_dataset(
                landing_dir=cfg.landing_dir,
                seed=int(g.get("seed", 42)),
                n_customers=int(g.get("n_customers", 1200)),
                n_products=int(g.get("n_products", 120)),
                n_orders=int(g.get("n_orders", 6500)),
                n_clickstream_events=int(g.get("n_clickstream_events", 24000)),
                history_days=int(g.get("history_days", 180)),
                dirty_rate=float(g.get("dirty_rate", 0.025)),
                duplicate_rate=float(g.get("duplicate_rate", 0.02)),
                late_arrival_rate=float(g.get("late_arrival_rate", 0.04)),
            )
            log_event(logger, "Generated upstream multi-source feeds", counts=gen_counts)

        # Bronze
        bronze_results = load_bronze_layer(cfg, run_id)
        storage_format = next(iter(bronze_results.values()))["format"]
        log_event(
            logger,
            "Bronze layer load complete",
            datasets=len(bronze_results),
            format=storage_format,
            rows=sum(v["rows_in"] for v in bronze_results.values()),
        )

        # Silver + Contracts + Quarantine + SCD2
        silver_dfs, dq_reports = run_silver_layer(cfg, bronze_results, warehouse, run_id)
        total_q = sum(r.rows_quarantined for r in dq_reports.values())
        log_event(
            logger,
            "Silver layer & data contract validation complete",
            tables=len(silver_dfs),
            quarantined_rows=total_q,
        )

        # Gold Star Schema + Marts + Reconciliation
        gold_dfs, reconciliation = run_gold_layer(cfg, silver_dfs, warehouse, run_id)
        log_event(logger, "Gold Star Schema & marts complete", reconciliation=reconciliation)

        # Apply Governance Views (RBAC Masked Views)
        rbac_sql_path = cfg.root_dir / "sql" / "governance" / "rbac_policies.sql"
        if rbac_sql_path.exists():
            warehouse.executescript(rbac_sql_path.read_text(encoding="utf-8"))

        # Governance Outputs (Lineage + Living Data Catalog)
        lineage = export_lineage(cfg.governance_dir)
        catalog_path = generate_data_catalog(cfg.contracts_dir, cfg.governance_dir, warehouse)

        # Audit + Anomaly Detection + Alerting
        duration_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(timezone.utc).isoformat()
        any_fail = any(r.status == "FAIL" for r in dq_reports.values()) or reconciliation["status"] == "FAIL"
        final_status = "FAIL" if any_fail else ("WARN" if total_q > 0 else "SUCCESS")

        scorecard = record_pipeline_audit(
            warehouse=warehouse,
            run_id=run_id,
            mode=mode,
            status=final_status,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            dq_reports=dq_reports,
            reconciliation=reconciliation,
            storage_format=storage_format,
            reports_dir=cfg.reports_dir,
        )
        anomalies = detect_volume_anomalies(
            warehouse, z_threshold=float(cfg.sla.get("max_volume_drop_zscore", 3.0))
        )
        alert_payload = build_slack_alert_payload(
            channel=cfg.slack_channel,
            run_id=run_id,
            severity="CRITICAL" if final_status == "FAIL" else ("WARN" if anomalies or total_q > 0 else "INFO"),
            title=f"Pipeline {mode.upper()} Run Finished ({final_status})",
            details={
                "Run ID": run_id[:8],
                "Duration": f"{duration_ms} ms",
                "Rows In": scorecard["total_rows_in"],
                "Quarantined": scorecard["total_rows_quarantined"],
                "Pass Rate": f"{scorecard['overall_pass_rate_pct']}%",
                "Gold Net Revenue": f"${reconciliation['gold_fact_orders_net_usd']:,.2f}",
                "Reconciliation": reconciliation["status"],
                "Backend": f"{warehouse.backend}/{storage_format}",
            },
            anomalies=anomalies,
        )
        emit_alert(cfg.logs_dir, alert_payload)

        # Interactive HTML Executive & Governance Dashboard
        dashboard_path = generate_html_dashboard(warehouse, cfg.reports_dir, cfg.governance_dir)
        log_event(
            logger,
            "Pipeline run completed",
            status=final_status,
            duration_ms=duration_ms,
            dashboard=str(dashboard_path),
            catalog=str(catalog_path),
        )

        return {
            "run_id": run_id,
            "status": final_status,
            "duration_ms": duration_ms,
            "warehouse_backend": warehouse.backend,
            "storage_format": storage_format,
            "generated_counts": gen_counts,
            "scorecard": scorecard,
            "reconciliation": reconciliation,
            "anomalies": anomalies,
            "lineage_nodes": lineage["node_count"],
            "lineage_edges": lineage["edge_count"],
            "dashboard_path": str(dashboard_path),
            "catalog_path": str(catalog_path),
            "silver_table_count": len(silver_dfs),
            "gold_table_count": len(gold_dfs),
        }
    finally:
        warehouse.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="OmniPulse Lakehouse End-to-End CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run full end-to-end pipeline")
    p_run.add_argument("--skip-generate", action="store_true", help="Reuse existing landing data")
    p_run.add_argument("--base-dir", type=str, default=None, help="Override runtime output directory")

    p_inc = sub.add_parser("incremental", help="Append CDC incremental batch and re-run Medallion pipeline")
    p_inc.add_argument("--seed", type=int, default=999)

    p_gdpr = sub.add_parser("gdpr-forget", help="Execute GDPR Article 17 Right-to-be-Forgotten redaction")
    p_gdpr.add_argument("--customer-id", required=True)
    p_gdpr.add_argument("--reason", default="DSAR")

    sub.add_parser("dashboard", help="Regenerate interactive HTML dashboard from existing warehouse")

    args = parser.parse_args()
    base_override = Path(args.base_dir) if getattr(args, "base_dir", None) else None
    cfg = load_config(base_dir_override=base_override)

    if args.command == "run":
        result = run_full_pipeline(cfg, skip_generate=args.skip_generate, mode="full")
        print("\n=== OMNIPULSE PIPELINE SUMMARY ===")
        print(json.dumps(
            {
                "status": result["status"],
                "run_id": result["run_id"][:8],
                "duration_ms": result["duration_ms"],
                "backend": f"{result['warehouse_backend']} / {result['storage_format']}",
                "rows_in": result["scorecard"]["total_rows_in"],
                "rows_quarantined": result["scorecard"]["total_rows_quarantined"],
                "overall_pass_rate_pct": result["scorecard"]["overall_pass_rate_pct"],
                "reconciliation": result["reconciliation"],
                "dashboard": result["dashboard_path"],
            },
            indent=2,
        ))
    elif args.command == "incremental":
        inc_counts = append_incremental_batch(cfg.landing_dir, seed=args.seed)
        result = run_full_pipeline(cfg, skip_generate=True, mode="incremental")
        print(json.dumps({"incremental_injected": inc_counts, "status": result["status"], "reconciliation": result["reconciliation"]}, indent=2))
    elif args.command == "gdpr-forget":
        wh = SQLWarehouse(cfg.sqlite_path, cfg.duckdb_path, cfg.warehouse_backend)
        try:
            res = forget_customer(cfg, wh, args.customer_id, args.reason)
            generate_html_dashboard(wh, cfg.reports_dir, cfg.governance_dir)
            print(json.dumps(res, indent=2))
        finally:
            wh.close()
    elif args.command == "dashboard":
        wh = SQLWarehouse(cfg.sqlite_path, cfg.duckdb_path, cfg.warehouse_backend)
        try:
            path = generate_html_dashboard(wh, cfg.reports_dir, cfg.governance_dir)
            print(f"Dashboard regenerated: {path}")
        finally:
            wh.close()


if __name__ == "__main__":
    main()
