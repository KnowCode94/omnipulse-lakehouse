"""GDPR Article 17 — Right-to-be-Forgotten redaction workflow across Bronze, Silver, and Gold.

Redacts/anonymizes PII for a given `customer_id` while preserving aggregate financial
integrity (revenue, tax, order counts remain 100% accurate for accounting!).
Writes an immutable compliance audit entry to `ops_gdpr_requests`.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict

from omnipulse.config import PipelineConfig
from omnipulse.warehouse import SQLWarehouse


def forget_customer(
    cfg: PipelineConfig,
    warehouse: SQLWarehouse,
    customer_id: str,
    reason: str = "DSAR",
) -> Dict[str, Any]:
    now_ts = datetime.now(timezone.utc).isoformat()
    redacted_token = "redacted_" + hashlib.sha256(f"GDPR:{customer_id}:{now_ts}".encode("utf-8")).hexdigest()[:16]
    affected: Dict[str, int] = {}

    # 1. Redact Silver & Gold customer tables (preserve customer_sk & financial joins!)
    for tbl, updates in [
        (
            "silver_customers_scd2",
            f"email_hash='{redacted_token}', email_masked='REDACTED', phone_hash='{redacted_token}', name_masked='REDACTED'",
        ),
        (
            "dim_customer",
            f"email_hash='{redacted_token}', email_masked='REDACTED', phone_hash='{redacted_token}', name_masked='REDACTED'",
        ),
        (
            "silver_clickstream",
            "ip_masked='0.0.xxx.xxx'",
        ),
    ]:
        if warehouse.table_exists(tbl):
            cnt_df = warehouse.query_df(f"SELECT COUNT(*) AS c FROM {tbl} WHERE customer_id = '{customer_id}'")
            cnt = int(cnt_df["c"].iloc[0])
            if cnt > 0:
                warehouse.execute(f"UPDATE {tbl} SET {updates} WHERE customer_id = '{customer_id}'")
            affected[tbl] = cnt

    # 2. Redact raw landing JSONL record (tombstone PII in place for re-run compliance)
    landing_cust = cfg.landing_dir / "customers.jsonl"
    landing_redacted = 0
    if landing_cust.exists():
        new_lines = []
        with open(landing_cust, "r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("customer_id") == customer_id:
                    rec["email"] = "redacted@gdpr.invalid"
                    rec["full_name"] = "REDACTED"
                    rec["phone"] = None
                    landing_redacted += 1
                new_lines.append(json.dumps(rec))
        landing_cust.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    affected["landing_customers_jsonl"] = landing_redacted

    # 3. Record immutable compliance audit trail
    warehouse.execute(
        """
        CREATE TABLE IF NOT EXISTS ops_gdpr_requests (
            request_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            redacted_token TEXT NOT NULL,
            affected_tables_json TEXT NOT NULL,
            executed_at TEXT NOT NULL
        )
        """
    )
    req_id = f"GDPR-{hashlib.sha256((customer_id + now_ts).encode()).hexdigest()[:10].upper()}"
    warehouse.execute(
        "INSERT INTO ops_gdpr_requests (request_id, customer_id, reason, redacted_token, affected_tables_json, executed_at) VALUES (?, ?, ?, ?, ?, ?)",
        (req_id, customer_id, reason, redacted_token, json.dumps(affected), now_ts),
    )

    return {
        "request_id": req_id,
        "customer_id": customer_id,
        "reason": reason,
        "redacted_token": redacted_token,
        "affected_rows": affected,
        "executed_at": now_ts,
    }
