# 04. Data Governance, Security & GDPR Compliance

## 1. Pillars of Governance Implemented
1. **Declarative Data Contracts (`contracts/*.yml`)**: Ownership, schema, types, regex, ranges, enum values, freshness SLA, and PII labels live as versioned code reviewed via PR.
2. **PII Classification & Minimization**:
   - `CONFIDENTIAL_PII`: `email`, `full_name`, `phone` → hashed (`SHA-256(salt + value)`) + display-masked in Silver/Gold; salt sourced from `OMNIPULSE_PII_SALT` env var (AWS Secrets Manager / KMS in production).
   - `SENSITIVE_PII`: `ip_address` → truncated to `/16` prefix (`x.y.xxx.xxx`) in Silver.
3. **RBAC Least-Privilege Access Matrix** (see [`sql/governance/rbac_policies.sql`](../sql/governance/rbac_policies.sql)):

| Role | Bronze Raw | Silver Tables | Gold Masked Views | Gold Financial Marts | Quarantine/DLQ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `data_platform_eng` | RW | RW | R | R | RW |
| `analytics_eng` | - | R | R | RW | R |
| `bi_analyst` | - | - | **`vw_gov_analyst_customers`** | R | - |
| `finance_auditor` | - | - | **`vw_gov_finance_reconciliation`** | R | - |
| `executive_viewer` | - | - | **`vw_gov_exec_monthly_summary`** | R | - |

4. **Automated Lineage & Living Data Catalog**:
   - Every run exports [`governance/lineage.json`](../governance/lineage.json), [`governance/lineage.mmd`](../governance/lineage.mmd), and [`governance/data_catalog.md`](../governance/data_catalog.md) with live row counts and PII inventory.
5. **GDPR Article 17 — Right-to-be-Forgotten Workflow**:
   - Command: `python -m omnipulse.pipeline gdpr-forget --customer-id CUST-00010 --reason "DSAR-2026-1042"`
   - Redacts plaintext PII in landing JSONL, replaces `email_hash`/`phone_hash`/`email_masked`/`name_masked` in Silver & Gold, masks IP prefixes in clickstream, **preserves `customer_sk` & financial revenue totals**, and writes an immutable entry to `ops_gdpr_requests`.
6. **Cloud Security Controls (Terraform Blueprint)**:
   - Customer-managed **AWS KMS** key with annual rotation encrypting all 4 S3 zones.
   - Public access blocked on all buckets; bucket versioning enabled for rollback.
   - Retention policies: Bronze archived to Glacier IR after 365 days (7-yr audit retention), Quarantine auto-expired after 90 days.
