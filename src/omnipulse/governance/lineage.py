"""Automated table- and column-level data lineage graph exporter (JSON + Mermaid DAG)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


LINEAGE_EDGES: List[Dict[str, Any]] = [
    {"source": "landing.orders.jsonl", "target": "bronze.orders", "transform": "raw_ingest+metadata"},
    {"source": "landing.order_items.csv", "target": "bronze.order_items", "transform": "raw_ingest+metadata"},
    {"source": "landing.customers.jsonl", "target": "bronze.customers", "transform": "raw_ingest+metadata"},
    {"source": "landing.products.csv", "target": "bronze.products", "transform": "raw_ingest+metadata"},
    {"source": "landing.payments.jsonl", "target": "bronze.payments", "transform": "raw_ingest+metadata"},
    {"source": "landing.clickstream.jsonl", "target": "bronze.clickstream", "transform": "raw_ingest+metadata"},
    {"source": "landing.fx_rates.csv", "target": "bronze.fx_rates", "transform": "raw_ingest+metadata"},
    {"source": "bronze.orders", "target": "silver.orders", "transform": "contract_dq+dedup+late_flag"},
    {"source": "bronze.order_items", "target": "silver.order_items", "transform": "contract_dq+fk_filter+fx_norm"},
    {"source": "bronze.orders", "target": "silver.order_items", "transform": "currency_order_date_lookup"},
    {"source": "bronze.fx_rates", "target": "silver.order_items", "transform": "fx_rate_to_usd"},
    {"source": "bronze.customers", "target": "silver.customers_scd2", "transform": "contract_dq+pii_sha256+scd2"},
    {"source": "bronze.products", "target": "silver.products", "transform": "contract_dq+margin_calc"},
    {"source": "bronze.payments", "target": "silver.payments", "transform": "contract_dq+fx_norm+signed_amt"},
    {"source": "bronze.fx_rates", "target": "silver.payments", "transform": "fx_rate_to_usd"},
    {"source": "bronze.clickstream", "target": "silver.clickstream", "transform": "contract_dq+ip_mask"},
    {"source": "silver.customers_scd2", "target": "gold.dim_customer", "transform": "scd2_conformed_dim"},
    {"source": "silver.products", "target": "gold.dim_product", "transform": "product_dim"},
    {"source": "silver.orders", "target": "gold.dim_date", "transform": "calendar_spine"},
    {"source": "silver.orders", "target": "gold.dim_channel", "transform": "channel_dim"},
    {"source": "silver.orders", "target": "gold.fact_orders", "transform": "order_line_grain_join"},
    {"source": "silver.order_items", "target": "gold.fact_orders", "transform": "line_metrics_usd"},
    {"source": "gold.dim_customer", "target": "gold.fact_orders", "transform": "point_in_time_scd2_sk"},
    {"source": "gold.dim_product", "target": "gold.fact_orders", "transform": "cogs_margin_lookup"},
    {"source": "silver.payments", "target": "gold.fact_payments", "transform": "cashflow_reconciliation"},
    {"source": "silver.clickstream", "target": "gold.fact_clickstream_sessions", "transform": "sessionization_funnel"},
    {"source": "gold.fact_orders", "target": "gold.mart_daily_executive_kpi", "transform": "daily_kpi_rollup"},
    {"source": "gold.fact_payments", "target": "gold.mart_daily_executive_kpi", "transform": "net_cash_refund_rate"},
    {"source": "gold.fact_clickstream_sessions", "target": "gold.mart_daily_executive_kpi", "transform": "dau_cvr_join"},
    {"source": "gold.fact_orders", "target": "gold.mart_customer_360", "transform": "rfm_ltv_churn_risk"},
    {"source": "gold.dim_customer", "target": "gold.mart_customer_360", "transform": "current_profile"},
    {"source": "gold.fact_orders", "target": "gold.mart_product_performance", "transform": "abc_pareto_margin"},
    {"source": "gold.fact_orders", "target": "gold.mart_cohort_retention", "transform": "monthly_cohort_matrix"},
    {"source": "gold.fact_clickstream_sessions", "target": "gold.mart_funnel_conversion", "transform": "channel_device_funnel"},
]

COLUMN_LINEAGE: List[Dict[str, str]] = [
    {"target": "gold.fact_orders.net_revenue_usd", "sources": "silver.order_items.unit_price_local, quantity, line_discount_local, silver.fx_rates.rate_to_usd", "rule": "(unit_price * qty - discount) * rate_to_usd"},
    {"target": "gold.fact_orders.customer_sk", "sources": "silver.orders.customer_id, order_timestamp, gold.dim_customer.valid_from, valid_to", "rule": "Point-in-time SCD2 range join"},
    {"target": "gold.fact_orders.gross_margin_usd", "sources": "gold.fact_orders.net_revenue_usd, gold.dim_product.unit_cost_usd, quantity", "rule": "net_revenue_usd - (unit_cost_usd * quantity)"},
    {"target": "gold.dim_customer.email_hash", "sources": "bronze.customers.email, ENV(OMNIPULSE_PII_SALT)", "rule": "SHA256(salt + ':' + lower(email))"},
    {"target": "gold.dim_customer.email_masked", "sources": "bronze.customers.email", "rule": "First 2 chars + '***@' + domain"},
    {"target": "gold.fact_payments.signed_amount_usd", "sources": "bronze.payments.amount_local, payment_type, silver.fx_rates.rate_to_usd", "rule": "+amt for charge, -amt for refund/chargeback"},
    {"target": "gold.mart_customer_360.churn_risk_tier", "sources": "gold.fact_orders.order_date, net_revenue_usd", "rule": "Recency days buckets: High(>60d), Medium(31-60d), Low(<=30d)"},
    {"target": "gold.mart_product_performance.abc_class", "sources": "gold.fact_orders.net_revenue_usd", "rule": "Pareto cumulative revenue share: A<=80%, B<=95%, C>95%"},
]


def export_lineage(governance_dir: Path) -> Dict[str, Any]:
    governance_dir.mkdir(parents=True, exist_ok=True)
    nodes_set = set()
    for e in LINEAGE_EDGES:
        nodes_set.add(e["source"])
        nodes_set.add(e["target"])

    nodes = []
    for n in sorted(nodes_set):
        layer = n.split(".")[0]
        nodes.append({"id": n, "layer": layer, "label": n.split(".", 1)[1]})

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "node_count": len(nodes),
        "edge_count": len(LINEAGE_EDGES),
        "nodes": nodes,
        "edges": LINEAGE_EDGES,
        "column_lineage": COLUMN_LINEAGE,
    }

    (governance_dir / "lineage.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Mermaid diagram export
    mmd_lines = ["flowchart LR"]
    for e in LINEAGE_EDGES:
        src_id = e["source"].replace(".", "_").replace("-", "_")
        tgt_id = e["target"].replace(".", "_").replace("-", "_")
        mmd_lines.append(f'    {src_id}["{e["source"]}"] -->|{e["transform"]}| {tgt_id}["{e["target"]}"]')
    (governance_dir / "lineage.mmd").write_text("\n".join(mmd_lines) + "\n", encoding="utf-8")

    return payload
