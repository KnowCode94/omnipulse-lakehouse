# OmniPulse Lakehouse — Living Data Catalog

> Auto-generated on `2026-12-26 10:55 UTC` | Warehouse Backend: `sqlite`

## 1. Source Data Contracts & PII Inventory

| Dataset | Owner | Domain | Version | Primary Key | Freshness SLA (h) | PII Columns |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `clickstream` | growth-analytics-team@omnipulse.io | product | 1.1.0 | `event_id` | 48 | `ip_address` |
| `customers` | crm-platform-team@omnipulse.io | customer | 1.3.0 | `customer_id, updated_at` | 72 | `email`, `full_name`, `phone` |
| `fx_rates` | treasury-data-team@omnipulse.io | finance | 1.0.0 | `rate_date, currency` | 72 | None |
| `order_items` | commerce-backend-team@omnipulse.io | commerce | 1.1.0 | `order_item_id` | 48 | None |
| `orders` | commerce-backend-team@omnipulse.io | commerce | 1.2.0 | `order_id` | 48 | None |
| `payments` | fintech-payments-team@omnipulse.io | finance | 1.2.0 | `payment_id` | 48 | None |
| `products` | merchandising-team@omnipulse.io | catalog | 1.0.0 | `product_id` | 168 | None |

## 2. PII Classification & Protection Controls

| Dataset | Column | Classification | Protection Control |
| :--- | :--- | :--- | :--- |
| `clickstream` | `ip_address` | **SENSITIVE_PII** | SHA-256 salted hash / masked in Silver+ |
| `customers` | `email` | **CONFIDENTIAL_PII** | SHA-256 salted hash / masked in Silver+ |
| `customers` | `full_name` | **CONFIDENTIAL_PII** | SHA-256 salted hash / masked in Silver+ |
| `customers` | `phone` | **CONFIDENTIAL_PII** | SHA-256 salted hash / masked in Silver+ |

## 3. Warehouse Table Inventory (Live Row Counts)

| Table / View | Row Count | Layer |
| :--- | ---: | :--- |
| `dim_channel` | 6 | DIM |
| `dim_customer` | 1,587 | DIM |
| `dim_date` | 180 | DIM |
| `dim_product` | 120 | DIM |
| `fact_clickstream_sessions` | 10,052 | FACT |
| `fact_orders` | 11,831 | FACT |
| `fact_payments` | 6,589 | FACT |
| `mart_cohort_retention` | 27 | MART |
| `mart_customer_360` | 1,200 | MART |
| `mart_daily_executive_kpi` | 188 | MART |
| `mart_funnel_conversion` | 24 | MART |
| `mart_product_performance` | 120 | MART |
| `ops_dq_results` | 7 | OPS |
| `ops_pipeline_runs` | 1 | OPS |
| `silver_clickstream` | 24,000 | SILVER |
| `silver_customers_scd2` | 1,587 | SILVER |
| `silver_fx_rates` | 820 | SILVER |
| `silver_order_items` | 11,831 | SILVER |
| `silver_orders` | 6,500 | SILVER |
| `silver_payments` | 6,589 | SILVER |
| `silver_products` | 120 | SILVER |
| `vw_gov_analyst_customers` | 1,587 | VW |
| `vw_gov_exec_monthly_summary` | 8 | VW |
| `vw_gov_finance_reconciliation` | 176 | VW |
