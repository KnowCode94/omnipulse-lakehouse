-- ============================================================================
-- OmniPulse Lakehouse — 12 Senior Data Engineer Interview SQL Showcase Queries
-- Every query runs directly against the live OmniPulse SQL Warehouse!
-- ============================================================================

-- Q1: Monthly Revenue, MoM Growth % (LAG window function) & Running YTD Total
WITH monthly AS (
    SELECT SUBSTR(metric_date, 1, 7) AS ym, ROUND(SUM(net_revenue_usd), 2) AS revenue
    FROM mart_daily_executive_kpi
    GROUP BY SUBSTR(metric_date, 1, 7)
)
SELECT
    ym,
    revenue,
    LAG(revenue) OVER (ORDER BY ym) AS prev_month_rev,
    ROUND((revenue - LAG(revenue) OVER (ORDER BY ym)) * 100.0 / NULLIF(LAG(revenue) OVER (ORDER BY ym), 0), 2) AS mom_growth_pct,
    ROUND(SUM(revenue) OVER (ORDER BY ym ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS cumulative_rev
FROM monthly
ORDER BY ym;

-- Q2: Top 3 Products per Category by Net Revenue (DENSE_RANK partition top-N)
WITH ranked AS (
    SELECT
        category, product_id, product_name, ROUND(net_revenue_usd, 2) AS rev,
        DENSE_RANK() OVER (PARTITION BY category ORDER BY net_revenue_usd DESC) AS rnk
    FROM mart_product_performance
)
SELECT category, rnk, product_id, product_name, rev
FROM ranked
WHERE rnk <= 3
ORDER BY category, rnk;

-- Q3: SCD Type 2 Point-in-Time Verification (orders attributed to historical loyalty tier!)
SELECT
    dc.loyalty_tier AS tier_at_order_time,
    COUNT(DISTINCT fo.order_id) AS orders_count,
    ROUND(SUM(fo.net_revenue_usd), 2) AS net_revenue_usd,
    ROUND(SUM(fo.net_revenue_usd) / NULLIF(COUNT(DISTINCT fo.order_id), 0), 2) AS aov_usd
FROM fact_orders fo
JOIN dim_customer dc ON fo.customer_sk = dc.customer_sk
WHERE fo.status = 'completed'
GROUP BY dc.loyalty_tier
ORDER BY net_revenue_usd DESC;

-- Q4: Customers with Loyalty Tier Upgrades (SCD2 history audit)
SELECT
    customer_id,
    COUNT(*) AS versions,
    MIN(valid_from) AS first_seen,
    MAX(CASE WHEN is_current = 1 THEN loyalty_tier END) AS current_tier
FROM dim_customer
GROUP BY customer_id
HAVING COUNT(*) > 1
ORDER BY versions DESC, customer_id
LIMIT 10;

-- Q5: Customer RFM Quintile Segmentation (NTILE window function)
WITH rfm AS (
    SELECT
        customer_id,
        recency_days,
        total_orders AS frequency,
        lifetime_value_usd AS monetary
    FROM mart_customer_360
    WHERE total_orders > 0
)
SELECT
    customer_id,
    NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
    NTILE(5) OVER (ORDER BY frequency ASC) AS f_score,
    NTILE(5) OVER (ORDER BY monetary ASC) AS m_score,
    ROUND(monetary, 2) AS ltv_usd
FROM rfm
ORDER BY ltv_usd DESC
LIMIT 15;

-- Q6: Pareto / ABC Revenue Concentration Summary
SELECT
    abc_class,
    COUNT(*) AS products_count,
    ROUND(SUM(net_revenue_usd), 2) AS total_rev_usd,
    ROUND(AVG(margin_pct), 2) AS avg_margin_pct
FROM mart_product_performance
GROUP BY abc_class
ORDER BY abc_class;

-- Q7: Channel x Device Funnel Drop-Off Rates
SELECT
    channel,
    device_type,
    sessions,
    ROUND(product_views * 100.0 / NULLIF(sessions, 0), 1) AS view_rate_pct,
    ROUND(add_to_carts * 100.0 / NULLIF(product_views, 0), 1) AS cart_rate_pct,
    ROUND(checkouts * 100.0 / NULLIF(add_to_carts, 0), 1) AS checkout_rate_pct,
    overall_cvr_pct
FROM mart_funnel_conversion
ORDER BY overall_cvr_pct DESC
LIMIT 12;

-- Q8: Repeat Purchase Interval (Average days between consecutive orders per customer)
WITH ord_dates AS (
    SELECT DISTINCT customer_id, order_date
    FROM fact_orders
    WHERE status = 'completed'
),
gaps AS (
    SELECT
        customer_id,
        order_date,
        LAG(order_date) OVER (PARTITION BY customer_id ORDER BY order_date) AS prev_date,
        JULIANDAY(order_date) - JULIANDAY(LAG(order_date) OVER (PARTITION BY customer_id ORDER BY order_date)) AS days_between
    FROM ord_dates
)
SELECT
    COUNT(*) AS repeat_order_pairs,
    ROUND(AVG(days_between), 2) AS avg_days_between_orders,
    ROUND(MIN(days_between), 2) AS min_gap,
    ROUND(MAX(days_between), 2) AS max_gap
FROM gaps
WHERE prev_date IS NOT NULL;

-- Q9: Payment Method Mix & Effective Processing Fee Rate
SELECT
    payment_method,
    COUNT(*) AS tx_count,
    ROUND(SUM(amount_usd), 2) AS volume_usd,
    ROUND(SUM(processing_fee_usd), 2) AS fees_usd,
    ROUND(SUM(processing_fee_usd) * 100.0 / NULLIF(SUM(amount_usd), 0), 2) AS effective_fee_pct
FROM fact_payments
WHERE payment_type = 'charge' AND payment_status = 'settled'
GROUP BY payment_method
ORDER BY volume_usd DESC;

-- Q10: Late-Arriving Order Impact Analysis
SELECT
    is_late_arrival,
    COUNT(DISTINCT order_id) AS orders_count,
    ROUND(SUM(net_revenue_usd), 2) AS revenue_usd
FROM fact_orders
GROUP BY is_late_arrival;

-- Q11: Data Quality Pass Rate Trend Across Pipeline Runs
SELECT
    dataset,
    rows_in,
    rows_valid,
    rows_quarantined,
    duplicates_detected,
    pass_rate_pct,
    status
FROM ops_dq_results
ORDER BY pass_rate_pct ASC, dataset;

-- Q12: Board Executive Monthly Summary via Governed RBAC View
SELECT * FROM vw_gov_exec_monthly_summary;
