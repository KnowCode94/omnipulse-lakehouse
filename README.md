# OmniPulse Lakehouse — End-to-End Enterprise Data Engineering Platform

[![CI Pipeline](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=github-actions&logoColor=white)](.github/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Architecture](https://img.shields.io/badge/Architecture-Medallion%20%7C%20Kimball%20Star-00A67E)](docs/02_architecture_and_design.md)
[![Governance](https://img.shields.io/badge/Governance-Data%20Contracts%20%7C%20PII%20%7C%20GDPR-6F42C1)](docs/04_governance_security_and_compliance.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **OmniPulse Lakehouse** is a production-grade, portfolio-ready **End-to-End Data Engineering Project** covering the entire data lifecycle: **Business Discovery → Architecture & ADRs → Multi-Source Ingestion (Batch + CDC + Clickstream) → Medallion Lakehouse (Bronze / Silver / Gold) → Shift-Left Data Contracts & Quarantine/DLQ → SCD Type 2 & Kimball Star Schema → Governance (PII Masking, RBAC, Lineage, GDPR Forget) → Testing & Idempotency → Orchestration (Airflow), IaC (Terraform), Docker & CI/CD → Executive & Data Observability Dashboards**.

Zero cloud bill required: **runs 100% locally out of the box** using Python + Pandas + SQLite/DuckDB + Hive-partitioned lakehouse storage, and ships with production blueprints for **AWS S3 + Glue + KMS + Terraform + dbt + Apache Airflow + Streamlit + GitHub Actions**.

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Sources["1. Upstream Sources"]
        S1["Orders API / CDC Events<br/>(JSONL + Late Updates)"]
        S2["Order Items & Catalog<br/>(CSV / Snapshot)"]
        S3["Customer CRM Changes<br/>(SCD Type 2 Feed)"]
        S4["Multi-Currency Payments<br/>(USD/EUR/GBP/INR + Refunds)"]
        S5["Web/App Clickstream<br/>(Session Funnel Events)"]
        S6["FX Rates Feed<br/>(Daily Reference)"]
    end

    subgraph Bronze["2. Bronze Layer (Raw Immutable)"]
        B1["Hive-Partitioned Raw Zone<br/>dt=YYYY-MM-DD"]
        B2["Snapshot Manifests<br/>(_manifest/ ACID log)"]
        B3["Schema Hash & Watermarks"]
    end

    subgraph Quality["3. Shift-Left Quality Gate"]
        Q1["YAML Data Contracts<br/>(contracts/*.yml)"]
        Q2["Quarantine / DLQ Zone<br/>(data/quarantine/)"]
    end

    subgraph Silver["4. Silver Layer (Conformed & Governed)"]
        SV1["Deduplication & Cleansing"]
        SV2["PII Salted SHA-256 Masking"]
        SV3["FX Normalization to USD"]
        SV4["SCD Type 2 Customer History"]
    end

    subgraph Gold["5. Gold Layer (Kimball Star Schema & Marts)"]
        G1["dim_customer (SCD2) | dim_product<br/>dim_date | dim_channel"]
        G2["fact_orders | fact_payments<br/>fact_clickstream_sessions"]
        G3["5 Executive & Product Marts<br/>KPIs, C360, Cohort, Funnel, ABC"]
    end

    subgraph Serving["6. Governance, Ops & BI"]
        O1["Audit Log & Volume Anomaly Alerts"]
        O2["Table/Column Lineage & Catalog"]
        O3["GDPR Right-to-be-Forgotten"]
        O4["Interactive HTML Portal & Streamlit"]
    end

    Sources --> Bronze --> Quality
    Quality -->|Valid Rows| Silver
    Quality -->|Failed Rows| Q2
    Silver --> Gold --> Serving
    Bronze -.-> O1
    Silver -.-> O2
    Silver -.-> O3
```

---

## Key Engineering Highlights (Interview Differentiators)

| Capability | What Is Implemented in This Repo | Where to Look |
| :--- | :--- | :--- |
| **Full SDLC & Design** | Requirements, KPI glossary, SLA/SLO matrix, capacity math, 5 ADRs, ERD | [`docs/01_requirements_and_discovery.md`](docs/01_requirements_and_discovery.md), [`docs/02_architecture_and_design.md`](docs/02_architecture_and_design.md) |
| **Multi-Source + Dirty Data** | Realistic synthetic generator producing Orders, Items, Customers (CDC tier changes), Products, Payments (multi-FX + refunds), Clickstream + **injected duplicates, nulls, bad timestamps, negative prices, orphan FKs, schema drift & late arrivals** | [`src/omnipulse/ingestion/data_generator.py`](src/omnipulse/ingestion/data_generator.py) |
| **Bronze Raw Immutable Zone** | Hive-style partitioning (`dt=YYYY-MM-DD`), metadata columns (`_ingested_at`, `_run_id`, `_source_file`, `_schema_hash`), snapshot manifests | [`src/omnipulse/storage.py`](src/omnipulse/storage.py), [`src/omnipulse/ingestion/bronze_loader.py`](src/omnipulse/ingestion/bronze_loader.py) |
| **Data Contracts & Quarantine/DLQ** | 7 declarative YAML contracts enforcing schema, types, nullability, ranges, regex, accepted values, freshness SLAs, and quarantine routing with error codes | [`contracts/`](contracts/), [`src/omnipulse/quality/`](src/omnipulse/quality/) |
| **Silver Layer + SCD Type 2** | Deduplication by event watermark, FX conversion to USD, salted SHA-256 PII masking, **point-in-time SCD Type 2** `dim_customer` | [`src/omnipulse/transformation/silver_transformer.py`](src/omnipulse/transformation/silver_transformer.py) |
| **Kimball Star Schema & Marts** | 4 dimensions + 3 fact tables + 5 analytical marts (`executive_kpi`, `customer_360`, `product_performance`, `cohort_retention`, `funnel_conversion`) + Bronze-to-Gold reconciliation | [`src/omnipulse/transformation/gold_mart_builder.py`](src/omnipulse/transformation/gold_mart_builder.py), [`docs/03_data_modeling_and_erd.md`](docs/03_data_modeling_and_erd.md) |
| **Governance & GDPR Compliance** | Automated column/table lineage (JSON + Mermaid), auto-generated Data Catalog, RBAC SQL masked views, **GDPR Right-to-be-Forgotten** across all layers with audit trail | [`src/omnipulse/governance/`](src/omnipulse/governance/), [`sql/governance/rbac_policies.sql`](sql/governance/rbac_policies.sql) |
| **Observability & Alerting** | Structured JSON logs, `ops_pipeline_runs`, `ops_dq_results`, z-score volume anomaly checks, Slack/Webhook alert payloads, on-call runbook | [`src/omnipulse/observability/`](src/omnipulse/observability/), [`docs/05_operations_monitoring_and_runbook.md`](docs/05_operations_monitoring_and_runbook.md) |
| **Enterprise Blueprint** | Mirror **dbt** project, **Apache Airflow** DAG, **Streamlit** app, **Docker/Compose**, **Terraform** AWS S3/KMS/Glue/IAM/CloudWatch IaC, **GitHub Actions CI/CD** | [`dbt_omnipulse/`](dbt_omnipulse/), [`orchestration/`](orchestration/), [`infra/terraform/`](infra/terraform/), [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| **Visualizations & Portfolio** | Self-contained interactive HTML Executive + Governance + Lineage dashboard (`reports/dashboard.html`) — host directly on GitHub Pages | [`src/omnipulse/visualization/dashboard_generator.py`](src/omnipulse/visualization/dashboard_generator.py) |
| **Interview Mastery Pack** | Elevator pitches, STAR stories, **32 real DE interview Q&As** tied to repo code, system design script, resume bullets | [`docs/06_interview_prep_guide.md`](docs/06_interview_prep_guide.md), [`docs/07_portfolio_and_git_guide.md`](docs/07_portfolio_and_git_guide.md) |

---

## Quickstart (Runs Locally in < 30 Seconds)

### Option A — Windows PowerShell
```powershell
.\scripts\run_pipeline.ps1
```

### Option B — Python CLI (Any OS)
```bash
# 1. Optional: install full enterprise extras (duckdb, pyarrow, dbt, streamlit)
# pip install -r requirements.txt

# 2. Run the full end-to-end Lakehouse pipeline (Generate -> Bronze -> DQ -> Silver -> Gold -> Governance -> Dashboard)
PYTHONPATH=src python -m omnipulse.pipeline run

# 3. Demonstrate idempotency (re-run safely without duplicating facts or corrupting SCD2)
PYTHONPATH=src python -m omnipulse.pipeline run --skip-generate

# 4. Run incremental CDC + late-arriving batch simulation
PYTHONPATH=src python -m omnipulse.pipeline incremental

# 5. Execute GDPR Right-to-be-Forgotten for a customer
PYTHONPATH=src python -m omnipulse.pipeline gdpr-forget --customer-id CUST-00010 --reason "DSAR-2026-1042"

# 6. Run automated test suite
pytest -v

# 7. Run 12 interview-grade SQL showcase queries
PYTHONPATH=src python scripts/export_sample_queries.py
```

Open [`reports/dashboard.html`](reports/dashboard.html) in any browser to explore the **Executive KPIs, Cohort Retention Heatmap, Funnel Conversion, Data Quality Scorecard, Quarantine Breakdown, SLA Observability, and Interactive Lineage DAG**.

---

## Repository Structure

```text
omnipulse-lakehouse/
├── configs/                # Central YAML configuration (SLAs, paths, thresholds)
├── contracts/              # 7 declarative shift-left YAML data contracts
├── src/omnipulse/          # Production Python package (modular, typed, tested)
│   ├── ingestion/          # Synthetic multi-source generator + Bronze raw loader
│   ├── quality/            # Contract validator + Quarantine/DLQ router
│   ├── transformation/     # Silver cleansing/SCD2 + Gold Kimball Star & marts
│   ├── governance/         # Lineage extractor, Data Catalog generator, GDPR forget
│   ├── observability/      # Audit logger, anomaly detector, alerting payloads
│   └── visualization/      # Self-contained interactive HTML dashboard builder
├── sql/                    # DDL schemas, RBAC policies, 12 interview SQL queries
├── dbt_omnipulse/          # Complete cloud-ready dbt project mirroring SQL logic
├── dashboards/             # Optional Streamlit multi-page live analytics app
├── orchestration/airflow/  # Production Apache Airflow DAG with TaskGroups & SLAs
├── infra/terraform/        # AWS S3 Medallion + KMS + IAM + Glue + CloudWatch IaC
├── docker/                 # Dockerfile + Docker Compose local stack
├── .github/workflows/      # GitHub Actions CI/CD workflow
├── tests/                  # Unit, integration, reconciliation, idempotency & GDPR tests
├── docs/                   # 7 comprehensive SDLC, ADR, runbook & interview prep guides
├── governance/             # Auto-generated lineage.json, lineage.mmd, data_catalog.md
└── reports/                # Auto-generated dashboard.html & dq_scorecard.json
```

---

## Documentation Roadmap

Read these in order for interviews or portfolio reviews:
1. [Requirements & Business Discovery](docs/01_requirements_and_discovery.md)
2. [Architecture, Design & ADRs](docs/02_architecture_and_design.md)
3. [Data Modeling & Kimball Star Schema ERD](docs/03_data_modeling_and_erd.md)
4. [Governance, Security & GDPR Compliance](docs/04_governance_security_and_compliance.md)
5. [Operations, Monitoring & Incident Runbook](docs/05_operations_monitoring_and_runbook.md)
6. [Senior Data Engineer Interview Prep Guide](docs/06_interview_prep_guide.md)
7. [GitHub Portfolio, Resume Bullets & Deployment Guide](docs/07_portfolio_and_git_guide.md)

---

## License

MIT License — see [LICENSE](LICENSE).
