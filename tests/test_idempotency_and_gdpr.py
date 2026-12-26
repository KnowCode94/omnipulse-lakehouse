"""Integration tests verifying strict idempotency & GDPR Article 17 Right-to-be-Forgotten."""

from __future__ import annotations

from typing import Any, Dict

from omnipulse.config import PipelineConfig
from omnipulse.governance.gdpr_forget import forget_customer
from omnipulse.pipeline import run_full_pipeline
from omnipulse.warehouse import SQLWarehouse


def test_pipeline_is_strictly_idempotent(
    test_cfg: PipelineConfig, first_run_result: Dict[str, Any]
) -> None:
    wh = SQLWarehouse(test_cfg.sqlite_path, test_cfg.duckdb_path, test_cfg.warehouse_backend)
    before_orders = int(wh.query_df("SELECT COUNT(*) AS c FROM fact_orders")["c"].iloc[0])
    before_rev = float(wh.query_df("SELECT ROUND(SUM(net_revenue_usd), 2) AS r FROM fact_orders")["r"].iloc[0])
    before_scd = int(wh.query_df("SELECT COUNT(*) AS c FROM dim_customer")["c"].iloc[0])
    wh.close()

    # Re-run exact same landing dataset
    run_full_pipeline(test_cfg, skip_generate=True, mode="idempotency_check")

    wh = SQLWarehouse(test_cfg.sqlite_path, test_cfg.duckdb_path, test_cfg.warehouse_backend)
    try:
        after_orders = int(wh.query_df("SELECT COUNT(*) AS c FROM fact_orders")["c"].iloc[0])
        after_rev = float(wh.query_df("SELECT ROUND(SUM(net_revenue_usd), 2) AS r FROM fact_orders")["r"].iloc[0])
        after_scd = int(wh.query_df("SELECT COUNT(*) AS c FROM dim_customer")["c"].iloc[0])
        assert after_orders == before_orders
        assert after_rev == before_rev
        assert after_scd == before_scd
    finally:
        wh.close()


def test_gdpr_forget_redacts_pii_while_preserving_financials(
    test_cfg: PipelineConfig, first_run_result: Dict[str, Any]
) -> None:
    wh = SQLWarehouse(test_cfg.sqlite_path, test_cfg.duckdb_path, test_cfg.warehouse_backend)
    try:
        rev_before = float(wh.query_df("SELECT ROUND(SUM(net_revenue_usd), 2) AS r FROM fact_orders")["r"].iloc[0])
        target_cid = str(wh.query_df("SELECT customer_id FROM dim_customer LIMIT 1")["customer_id"].iloc[0])

        res = forget_customer(test_cfg, wh, target_cid, reason="PYTEST-DSAR")
        assert res["request_id"].startswith("GDPR-")

        masked = wh.query_df(f"SELECT DISTINCT email_masked, name_masked FROM dim_customer WHERE customer_id = '{target_cid}'")
        assert masked["email_masked"].iloc[0] == "REDACTED"
        assert masked["name_masked"].iloc[0] == "REDACTED"

        # Total financial revenue must remain 100% untouched!
        rev_after = float(wh.query_df("SELECT ROUND(SUM(net_revenue_usd), 2) AS r FROM fact_orders")["r"].iloc[0])
        assert rev_after == rev_before

        audit = wh.query_df(f"SELECT * FROM ops_gdpr_requests WHERE customer_id = '{target_cid}'")
        assert len(audit) >= 1
    finally:
        wh.close()
