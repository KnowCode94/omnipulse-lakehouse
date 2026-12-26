"""Integration tests verifying Gold Star Schema integrity, reconciliation & RBAC views."""

from __future__ import annotations

from typing import Any, Dict

from omnipulse.config import PipelineConfig
from omnipulse.warehouse import SQLWarehouse


def test_reconciliation_and_star_schema_integrity(
    test_cfg: PipelineConfig, first_run_result: Dict[str, Any]
) -> None:
    assert first_run_result["reconciliation"]["status"] == "PASS"
    assert first_run_result["reconciliation"]["delta_usd"] <= 0.05
    assert first_run_result["reconciliation"]["scd2_customers_with_history"] > 0

    wh = SQLWarehouse(test_cfg.sqlite_path, test_cfg.duckdb_path, test_cfg.warehouse_backend)
    try:
        # No duplicate fact primary keys
        dup_fo = wh.query_df(
            "SELECT COUNT(*) - COUNT(DISTINCT order_item_id) AS d FROM fact_orders"
        )["d"].iloc[0]
        assert int(dup_fo) == 0

        # Every customer_id has exactly ONE is_current=1 row in dim_customer
        bad_curr = wh.query_df(
            "SELECT COUNT(*) AS bad FROM (SELECT customer_id, SUM(is_current) AS s FROM dim_customer GROUP BY customer_id HAVING s != 1)"
        )["bad"].iloc[0]
        assert int(bad_curr) == 0

        # Every RBAC governance view is queryable
        for view in (
            "vw_gov_analyst_customers",
            "vw_gov_finance_reconciliation",
            "vw_gov_exec_monthly_summary",
        ):
            df = wh.query_df(f"SELECT * FROM {view} LIMIT 5")
            assert len(df) > 0
            assert "email" not in df.columns
    finally:
        wh.close()
