# 05. Operations, Monitoring & On-Call Incident Runbook

## 1. Observability Stack
- **Structured JSON Logging**: `logs/pipeline.jsonl` correlates every log line with `run_id`, stage, duration, and row counts.
- **Audit Warehouse Tables**:
  - `ops_pipeline_runs`: run status, duration, rows in/quarantined, revenue reconciliation status, backend.
  - `ops_dq_results`: per-dataset pass rate, duplicates, freshness hours, rule failure taxonomy, schema drift columns.
  - `ops_gdpr_requests`: immutable GDPR DSAR deletion audit log.
- **Volume Anomaly Detection**: Computes rolling z-score on daily order volume (`|z| >= 3.0` triggers warning alert).
- **Alerting**: Generates Slack Block Kit payloads written to `logs/alerts.jsonl` (wire webhook URL in prod).

## 2. Incident Playbook

### Incident 1: Upstream Schema Drift (`extra_columns_drift` alert)
- **Symptom**: `status = WARN` in `ops_dq_results` with non-empty `drift_columns_json` (e.g., `checkout_experiment_v2`).
- **Impact**: Zero downtime — Silver keeps canonical columns; extra column preserved safely in Bronze.
- **Action**: Confirm with `commerce-backend-team@omnipulse.io`; if approved, bump contract version in `contracts/orders_contract.yml` and propagate to Silver/Gold.

### Incident 2: Quarantine Spike (> 10% Failed Rows → `status = FAIL`)
- **Symptom**: Critical Slack alert; pipeline stops promoting bad batch silently.
- **Action**:
  1. Inspect `data/quarantine/<dataset>/quarantine_<run_id>.jsonl` and group by `error_reason`.
  2. Notify dataset owner from contract YAML.
  3. Once upstream fixes payload, re-run idempotently: `python -m omnipulse.pipeline run --skip-generate`.

### Incident 3: Bronze ↔ Silver ↔ Gold Revenue Reconciliation Mismatch (`delta_usd > $0.05`)
- **Action**: Check `ORPHAN_ORDER_FK` count in `ops_dq_results`, verify FX rate table completeness in `silver_fx_rates`, and check duplicate `order_item_id` handling before re-running Gold.

### Incident 4: Backfilling Historical Partitions
- Because Silver & Gold overwrites are deterministic and SCD2 keys are hashed from `(customer_id, record_version)`, any historical window can be replayed safely with zero duplicate revenue or corrupted history.

### Incident 5: Disaster Recovery (Corrupted Gold Table)
- **RTO**: `< 15 min` — drop Gold tables and rebuild directly from immutable `Bronze` partitions + `_manifest/` snapshots.
