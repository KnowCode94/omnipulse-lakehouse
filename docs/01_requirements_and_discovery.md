# 01. Requirements & Business Discovery

## 1. Executive Problem Statement
OmniPulse Commerce operates across 7 countries (`US`, `GB`, `DE`, `FR`, `IN`, `CA`, `AU`) and 4 currencies (`USD`, `EUR`, `GBP`, `INR`). Previously, leadership relied on disconnected CSV exports and raw transactional replicas, causing:
- **Revenue discrepancies** between Checkout (booked orders) and Finance (settled cash & refunds).
- **Look-ahead analytics bias**: past orders were joined to a customer's *current* loyalty tier instead of their tier at order time.
- **Silent data corruption**: malformed emails, duplicate CDC events, orphan order items, and negative prices leaked into executive dashboards.
- **Compliance risk**: raw PII (`email`, `phone`, `IP`) was exposed to analysts with no automated GDPR erasure workflow.

## 2. Stakeholder Personas & Analytical Needs

| Persona | Primary Questions | Key Serving Layer | SLA |
| :--- | :--- | :--- | :--- |
| **VP Finance / CFO** | What is Net Revenue vs GMV, FX-normalized to USD, net of refunds & processing fees? | `mart_daily_executive_kpi`, `vw_gov_finance_reconciliation` | Daily 06:00 UTC |
| **Head of Growth** | Which channel × device drives the highest funnel conversion? Where do users drop off? | `mart_funnel_conversion`, `fact_clickstream_sessions` | Daily 06:00 UTC |
| **CRM / Retention Lead** | What is M0–M5 cohort retention? Which high-LTV customers are at high churn risk? | `mart_customer_360`, `mart_cohort_retention` | Daily 06:00 UTC |
| **Merchandising** | Which top 20% SKUs generate 80% of revenue (Pareto ABC)? Which SKUs have high returns? | `mart_product_performance` | Daily 08:00 UTC |
| **DPO / Security** | Is PII masked/tokenized? Can we fulfill a GDPR Article 17 erasure within 24 hours? | `ops_gdpr_requests`, `vw_gov_analyst_customers` | < 24h DSAR |
| **Data Engineering** | Did every upstream feed pass its contract? Are late arrivals & volume drops alerted? | `ops_pipeline_runs`, `ops_dq_results`, `data/quarantine/` | Real-time run alert |

## 3. Canonical KPI Glossary (Single Source of Truth)
- **GMV (Gross Merchandise Value)**: Sum of `gross_amount_usd` across `completed` and `returned` orders before discounts.
- **Net Revenue (USD)**: `ROUND((unit_price_local * quantity - line_discount_local) * rate_to_usd, 2)` for `completed` + `returned` orders.
- **Gross Margin (USD)**: `net_revenue_usd - (unit_cost_usd * quantity)`.
- **AOV (Average Order Value)**: `SUM(net_revenue_usd) / COUNT(DISTINCT order_id)`.
- **Refund Rate (%)**: `SUM(refunds + chargebacks USD) / SUM(settled charges USD) * 100`.
- **Funnel CVR (%)**: `COUNT(DISTINCT sessions with purchase) / COUNT(DISTINCT total sessions) * 100`.
- **ABC Class**: Cumulative revenue share ranking (`A <= 80%`, `B <= 95%`, `C > 95%`).

## 4. Non-Functional Requirements & Capacity Math (Production Scale Blueprint)
- **Volume Target (Production Scale)**:
  - Orders: `250k orders/day` (~180 MB/day JSONL, ~25 MB/day Parquet ZSTD)
  - Clickstream: `50M events/day` (~12 GB/day raw JSONL, ~1.4 GB/day Parquet ZSTD)
  - Annual Lakehouse Footprint (raw + Silver + Gold): ~`1.2 TB/year` compressed Parquet
- **Reliability & Recovery Targets**:
  - **Idempotency**: Re-running any date partition or full pipeline yields zero duplicate rows.
  - **RPO**: `< 24 hours` (daily batch) / `< 5 minutes` (with Kafka/CDC streaming upgrade).
  - **RTO**: `< 30 minutes` full Gold rebuild from immutable Bronze.
- **Estimated AWS Production Monthly Cost (1.2 TB/yr Blueprint)**:
  - S3 Storage (Standard + Glacier IR lifecycle): `~$35/mo`
  - Compute (Airflow/ECS or Serverless DuckDB/Athena/Glue): `~$180–$350/mo`
  - Observability/KMS/CloudWatch: `~$40/mo`
  - **Total Lean Lakehouse Estimate**: **`~$255–$425/month`** (vs `$3,500+/mo` for over-provisioned always-on clusters).
