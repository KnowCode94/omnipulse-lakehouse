# 02. Architecture, System Design & ADRs

## 1. High-Level Architecture (Medallion Lakehouse)

```mermaid
flowchart TB
    subgraph Landing["Landing / Raw Ingestion"]
        L1["orders.jsonl (API/CDC)"]
        L2["order_items.csv"]
        L3["customers.jsonl (CDC)"]
        L4["products.csv"]
        L5["payments.jsonl (Multi-FX)"]
        L6["clickstream.jsonl"]
        L7["fx_rates.csv"]
    end

    subgraph Bronze["Bronze Zone (Immutable Raw)"]
        B["Hive-Partitioned (dt=YYYY-MM-DD)<br/>+ _ingested_at, _run_id, _source_file, _schema_hash<br/>+ Snapshot Manifest (_manifest/*.jsonl)"]
    end

    subgraph DQ["Shift-Left Quality Gate"]
        V["YAML Data Contracts Engine<br/>(contracts/*.yml)"]
        DLQ["Quarantine / DLQ Zone<br/>(data/quarantine/<dataset>/)"]
    end

    subgraph Silver["Silver Zone (Conformed & Governed)"]
        S["Deduped • Type-Enforced • FX-Normalized<br/>Salted SHA-256 PII Masked • SCD Type 2 History"]
    end

    subgraph Gold["Gold Zone (Kimball Star Schema & Marts)"]
        D["dim_customer (SCD2) | dim_product | dim_date | dim_channel"]
        F["fact_orders | fact_payments | fact_clickstream_sessions"]
        M["5 Analytical Marts + RBAC Masked Views"]
    end

    Landing --> Bronze --> V
    V -->|PASS| Silver
    V -->|FAIL ROW| DLQ
    Silver --> D & F --> M
```

## 2. Key Design Patterns Implemented
- **Idempotency**: Deterministic surrogate keys (`CSK-SHA256(customer_id + '_' + version)`), primary-key deduplication by latest `updated_at`, overwrite-by-partition writes.
- **Late-Arriving Data Handling**: Orders whose `updated_at - order_timestamp > 2 days` are flagged (`is_late_arrival = 1`) and safely updated in-place via `order_id` dedup without losing their original `order_date` partition.
- **Schema Drift Handling**: Bronze computes `_schema_hash` on every batch; extra upstream columns (e.g., `checkout_experiment_v2` in `orders`) are captured as `WARN` drift alerts in `ops_dq_results` without breaking downstream Silver/Gold contracts.
- **Time-Travel Manifest Log**: Every write appends an immutable JSON entry (`snapshot_id`, `committed_at`, `row_count`, `bytes_written`, `schema_hash`, `partitions`) under `data/_manifest/`.
- **Financial Reconciliation Gate**: Every run verifies `ABS(SUM(silver_order_items.net_line_amount_usd) - SUM(fact_orders.net_revenue_usd)) <= $0.05`.

## 3. Architecture Decision Records (ADRs)

### ADR-001: Medallion Architecture Over Single ETL Staging
- **Decision**: Separate immutable `Bronze`, conformed `Silver`, and modeled `Gold` layers.
- **Trade-off**: Slightly higher storage footprint (~1.4×), but enables **100% replayability**, regulatory audit, and independent debugging when business logic changes.

### ADR-002: Dual-Engine Abstraction (Zero-Install SQLite/JSONL.gz ↔ DuckDB/Parquet)
- **Decision**: Abstract storage ([`storage.py`](../src/omnipulse/storage.py)) and SQL warehouse ([`warehouse.py`](../src/omnipulse/warehouse.py)) to auto-upgrade to `DuckDB + Parquet` when installed while running cleanly out of the box on `SQLite + gzipped JSONL`.
- **Why**: Guarantees instant local reproducibility for reviewers/interviewers while mirroring a true OLAP Parquet lakehouse in Docker/Cloud.

### ADR-003: Shift-Left Quarantine (DLQ) Instead of Fail-Whole-Batch
- **Decision**: Bad rows failing declarative YAML contracts are routed to `data/quarantine/` with error codes rather than crashing the batch—unless quarantine rate exceeds `max_quarantine_rate_pct` (10%) or required columns vanish.
- **Why**: Prevents a single malformed checkout payload from blinding executive dashboards while still alerting engineers immediately.

### ADR-004: SCD Type 2 with Point-in-Time Surrogate Keys
- **Decision**: Track `country`, `segment`, `loyalty_tier` history in `dim_customer` using `valid_from`, `valid_to`, `is_current`, and join `fact_orders` on `order_timestamp BETWEEN valid_from AND valid_to`.
- **Why**: Prevents **look-ahead bias** when computing revenue by loyalty tier over time.

### ADR-005: Salted SHA-256 Tokenization + Masked Display Views Over Raw PII
- **Decision**: Raw `email`, `phone`, `full_name`, and `ip_address` never leave Bronze. Silver stores salted SHA-256 hashes (for deterministic joins & dedup) and display-masked strings (`aa***@example.com`).
- **Why**: Satisfies GDPR minimization and least-privilege analytics while preserving customer-level analytics capability.
