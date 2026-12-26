# 06. Senior Data Engineer Interview Prep Playbook

> Use this playbook to turn **OmniPulse Lakehouse** into your flagship interview story across FAANG, Databricks, Snowflake, Stripe, FinTech, and Product Analytics roles.

---

## 1. Elevator Pitches

### 60-Second Pitch (Recruiter / Hiring Manager Screen)
> "I built **OmniPulse Lakehouse**, an end-to-end multi-currency e-commerce and subscription analytics platform implementing the full data lifecycle—from requirements and ADRs through Bronze/Silver/Gold Medallion transformation, shift-left YAML data contracts with quarantine DLQ routing, SCD Type 2 customer history with point-in-time joins, automated column-level lineage, GDPR Article 17 erasure, Airflow/dbt/Terraform/Docker/CI-CD blueprints, and an executive analytics & data observability portal. It runs locally in seconds with zero cloud cost and validates itself via automated idempotency, reconciliation, and quality tests."

### 3-Minute Deep Dive (Technical Hiring Manager)
Walk through **5 concrete engineering decisions** in order:
1. **Business pain**: Finance vs Checkout mismatch + look-ahead bias on loyalty tiers + PII exposure.
2. **Ingestion & Bronze**: 7 heterogeneous feeds (JSONL API/CDC + CSV snapshots), Hive partitioning, `_schema_hash` drift detection, immutable metadata columns, snapshot manifests.
3. **Shift-Left Quality & Quarantine**: Declarative YAML contracts catching deliberately injected duplicates, null keys, bad timestamps, negative prices, orphan FKs, and schema drift — routing bad rows to DLQ instead of silently dropping them.
4. **Silver & Gold Modeling**: Salted SHA-256 PII masking, FX normalization to USD, deterministic SCD Type 2 surrogate keys, point-in-time `order_timestamp BETWEEN valid_from AND valid_to` join, Kimball Star Schema + 5 marts + `$0.05` revenue reconciliation gate.
5. **Production Readiness & Governance**: Living lineage/catalog, GDPR forget preserving accounting integrity, Airflow TaskGroups, dbt mirror, Terraform KMS/S3/Glue IaC, GitHub Actions CI, and self-contained HTML dashboard.

---

## 2. STAR Behavioral Stories (Tied Directly to Repo Evidence)
- **Data Quality Incident Prevented**: *"How did you handle dirty upstream data without breaking executive dashboards?"* → Reference `contracts/*.yml` + `src/omnipulse/quality/quarantine.py` + `max_quarantine_rate_pct` circuit breaker.
- **Subtle Analytics Bug Solved**: *"Tell me about a tricky data correctness issue you solved."* → Point-in-time SCD Type 2 join in `_point_in_time_customer_sk()` eliminating look-ahead bias on loyalty tier revenue attribution.
- **Compliance & Privacy Under Constraints**: *"How do you balance GDPR deletion with financial audit immutability?"* → Reference `gdpr_forget.py`: redacts PII in-place while preserving `customer_sk` and aggregate revenue totals, logging DSAR ID to `ops_gdpr_requests`.

---

## 3. 30 Technical Interview Questions & Crisp Answers

### Architecture & Lakehouse
1. **Why Medallion Architecture instead of a single warehouse?** → Separates immutable raw audit/replay (`Bronze`), conformed/cleansed reusable entities (`Silver`), and consumer-optimized Kimball marts (`Gold`). If business logic changes, replay from Bronze without touching source systems.
2. **What is the small files problem and how do you solve it?** → Millions of tiny KB files kill metadata listing & scan latency. Solve via daily/hourly Hive partitioning, `OPTIMIZE`/compaction targeting 128–512 MB Parquet files, and write-time coalescing.
3. **Parquet internals — why is it fast for analytics?** → Columnar storage (read only needed columns), dictionary/RLE/bit-packing encoding, ZSTD/Snappy compression, and min/max row-group statistics enabling predicate pushdown & data skipping.
4. **How do Delta Lake / Apache Iceberg provide ACID on object storage?** → Immutable data files + atomic commit transaction log (`_delta_log` / Iceberg snapshots). Modeled in simplified form in `src/omnipulse/storage.py` (`data/_manifest/*.jsonl`).
5. **DuckDB vs Apache Spark vs Snowflake vs Databricks?** → DuckDB excels for single-node in-process analytics (<100 GB–1 TB on fast NVMe) at near-zero cost; Spark/Databricks for multi-TB distributed ETL/ML; Snowflake for zero-ops concurrent multi-tenant SQL BI.
6. **Batch vs Streaming vs Micro-batch — how do you choose?** → Driven by business latency SLA + cost. Daily financial KPIs use batch/micro-batch; fraud detection uses streaming (Kafka + Flink). OmniPulse uses CDC-friendly batch with late-arrival flags.
7. **Lambda vs Kappa Architecture?** → Lambda maintains separate batch & stream codepaths (drift risk); Kappa processes everything through one replayable log. Modern Lakehouse unifies them via incremental streaming tables.
8. **How do you make a pipeline strictly idempotent?** → Deterministic surrogate keys, dedup by `(pk, updated_at)`, partition overwrites or SQL `MERGE`, and automated double-run tests (`tests/test_idempotency_and_gdpr.py`).

### Data Modeling & SQL
9. **Star Schema vs Snowflake Schema vs OBT (One Big Table)?** → Star optimizes BI readability & storage balance; Snowflake normalizes dims further (more joins); OBT pre-joins wide tables for columnar engines (DuckDB/BigQuery/ClickHouse) to trade storage for scan speed.
10. **What is grain and why declare it first?** → Defines what one single row represents (e.g., `fact_orders` = one order line-item). Mixing grains causes double-counting bugs in `SUM()`.
11. **SCD Type 1 vs Type 2 vs Type 3?** → Type 1 overwrites (bug fixes/product names), Type 2 adds new row with `valid_from/valid_to/is_current` (full history — `dim_customer`), Type 3 adds `prev_value` column (only 1 step back).
12. **How do you prevent look-ahead bias with SCD Type 2?** → Point-in-time range join (`order_timestamp BETWEEN valid_from AND valid_to`), NEVER join historical facts solely on `is_current = 1`.
13. **How do you handle late-arriving facts & dimensions?** → Keep event-time (`order_date`) separate from ingestion-time (`_ingested_at`), flag `is_late_arrival`, merge on business key, and optionally create inferred placeholder dimension members later updated.
14. **Explain `ROW_NUMBER()` vs `RANK()` vs `DENSE_RANK()`** → Ties: `ROW_NUMBER` assigns unique sequential numbers (great for dedup); `RANK` skips (`1,1,3`); `DENSE_RANK` does not skip (`1,1,2` — great for Top-N per category).
15. **How do you compute MoM growth and running totals in SQL?** → CTE aggregation + `LAG(rev) OVER (ORDER BY ym)` and `SUM(rev) OVER (ORDER BY ym ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)` (see Q1 in `sql/analytics/interview_sql_showcase.sql`).
16. **How do you solve data skew in distributed joins (Spark)?** → Broadcast small dim tables (`dim_product`, `dim_channel`), or salt hot join keys (`concat(key, '_', rand_bucket)`), or enable AQE skew join optimization.
17. **What are surrogate keys and why prefer them over natural keys?** → Immutable system keys (`customer_sk`) decouple warehouse history from source key reuse/renames and enable multiple SCD2 versions per `customer_id`.

### Data Quality, Governance & Security
18. **What is a Data Contract?** → A versioned producer-consumer agreement (`contracts/*.yml`) defining schema, semantics, SLAs, ownership, and PII classification enforced automatically in CI/CD and runtime.
19. **How do you handle bad records without losing data?** → Quarantine / Dead-Letter Queue (`data/quarantine/`) capturing raw payload + timestamp + error taxonomy + run ID for root-cause inspection & replay.
20. **What is Schema Drift and how did you design for it?** → Upstream adds/renames/drops columns. Compute `_schema_hash`; missing required columns fail fast; unexpected extra columns trigger `WARN` drift alert without silently breaking downstream BI.
21. **How do you verify financial accuracy end-to-end?** → Cross-layer reconciliation (`SUM(silver.net_line_amount_usd)` vs `SUM(gold.fact_orders.net_revenue_usd)` within `$0.05` tolerance).
22. **Hashing vs Encryption vs Masking for PII?** → Masking hides display (`aa***@x.com`); Hashing (`SHA-256 + secret salt`) enables joins irreversibly; Encryption (KMS/AES) is reversible with key access.
23. **How do you handle GDPR Article 17 without breaking revenue history?** → Redact/tombstone PII attributes in-place across landing/Silver/Gold while keeping surrogate keys and immutable numeric fact amounts intact (`gdpr_forget.py`).
24. **Data Lineage — table vs column level?** → Table lineage helps orchestration & blast-radius checks; column lineage traces KPI definitions (`gold.fact_orders.net_revenue_usd` → raw columns + FX rate) for root-cause debugging and audits.
25. **RBAC vs ABAC vs Row-Level Security (RLS)?** → RBAC grants access by role (`analyst_read`); ABAC by resource/user tags (`pii=true`); RLS filters rows dynamically (e.g., EU analysts see only `country IN ('DE','FR')`).

### Orchestration, Testing, Cloud & Cost
26. **Airflow best practices?** → Idempotent tasks, avoid heavy compute on scheduler/workers (push to SQL/Spark/ECS), TaskGroups, exponential backoff retries, SLA callbacks, `catchup=False` unless deliberate backfill.
27. **Why use dbt alongside Python?** → Python handles ingestion, APIs, contract enforcement, and binary/DLQ routing; dbt excels at version-controlled SQL modeling, DAG resolution, macros, lineage docs, and schema/data tests.
28. **How do you test data pipelines?** → Unit tests (pure transform logic like FX, PII, SCD2), Integration/E2E tests (fixture data → exact output), Idempotency tests (run twice = identical state), and Contract/DQ assertions (uniqueness, nulls, FK, reconciliation).
29. **How do you detect silent data anomalies?** → Volume z-score checks (`detect_volume_anomalies`), freshness SLA checks, null-rate spikes, and distribution drift alerts.
30. **Top 4 Cloud Lakehouse cost optimization levers?** → (1) Partition pruning & clustering, (2) Columnar Parquet/ZSTD compression, (3) S3 lifecycle tiering (`Glacier IR` for cold Bronze, 90-day DLQ expiry), (4) Right-sizing serverless/spot compute (DuckDB/Athena vs idle clusters).
