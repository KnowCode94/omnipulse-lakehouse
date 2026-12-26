-- ============================================================================
-- OmniPulse Lakehouse — RBAC & Masked Governance Views
-- Compatible with SQLite & DuckDB (blueprint for Snowflake/Databricks/Redshift)
-- ============================================================================

-- Role: ANALYST_READ (masked PII, no hashes, safe aggregated dimensions)
DROP VIEW IF EXISTS vw_gov_analyst_customers;
CREATE VIEW vw_gov_analyst_customers AS
SELECT
    customer_sk,
    customer_id,
    email_masked,
    name_masked,
    country,
    segment,
    loyalty_tier,
    acquisition_channel,
    signup_date,
    valid_from,
    valid_to,
    is_current
FROM dim_customer;

-- Role: FINANCE_AUDIT (settled revenue, fees, net cashflow reconciliation)
DROP VIEW IF EXISTS vw_gov_finance_reconciliation;
CREATE VIEW vw_gov_finance_reconciliation AS
SELECT
    o.order_date AS metric_date,
    ROUND(SUM(o.net_revenue_usd), 2) AS booked_net_revenue_usd,
    ROUND(SUM(o.gross_margin_usd), 2) AS booked_gross_margin_usd,
    COUNT(DISTINCT o.order_id) AS booked_orders
FROM fact_orders o
WHERE o.status IN ('completed', 'returned')
GROUP BY o.order_date;

-- Role: EXEC_SUMMARY (board-level KPI rollup, zero PII exposure)
DROP VIEW IF EXISTS vw_gov_exec_monthly_summary;
CREATE VIEW vw_gov_exec_monthly_summary AS
SELECT
    SUBSTR(metric_date, 1, 7) AS year_month,
    ROUND(SUM(gmv_usd), 2) AS gmv_usd,
    ROUND(SUM(net_revenue_usd), 2) AS net_revenue_usd,
    ROUND(SUM(gross_margin_usd), 2) AS gross_margin_usd,
    SUM(orders_count) AS total_orders,
    ROUND(SUM(net_revenue_usd) / NULLIF(SUM(orders_count), 0), 2) AS aov_usd,
    ROUND(SUM(refunds_usd) / NULLIF(SUM(settled_cash_in_usd), 0) * 100.0, 2) AS refund_rate_pct
FROM mart_daily_executive_kpi
GROUP BY SUBSTR(metric_date, 1, 7)
ORDER BY year_month;

-- Snowflake / Databricks Unity Catalog Production Reference Grants (Documentation)
-- GRANT USAGE ON SCHEMA gold TO ROLE analyst_read;
-- GRANT SELECT ON VIEW gold.vw_gov_analyst_customers TO ROLE analyst_read;
-- REVOKE SELECT ON TABLE bronze.customers FROM ROLE analyst_read;
-- ALTER TABLE gold.dim_customer SET ROW ACCESS POLICY rap_region_policy ON (country);
