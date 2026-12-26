"""Unit tests for YAML data contracts, schema drift detection & Quarantine/DLQ routing."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from omnipulse.config import PipelineConfig
from omnipulse.quality.contract_validator import validate_against_contract


def test_orders_contract_quarantines_bad_rows_and_detects_drift(tmp_path: Path, test_cfg: PipelineConfig) -> None:
    df = pd.DataFrame(
        [
            {
                "order_id": "ORD-000001",
                "customer_id": "CUST-00001",
                "order_timestamp": "2026-12-25T10:00:00",
                "updated_at": "2026-12-25T10:05:00",
                "status": "completed",
                "channel": "organic_search",
                "currency": "USD",
                "shipping_country": "US",
                "device_type": "desktop",
                "promo_code": None,
                "discount_pct": 10.0,
                "unexpected_new_col": "variant_b",
            },
            {
                "order_id": "ORD-000002",
                "customer_id": None,
                "order_timestamp": "BAD_TS",
                "updated_at": "2026-12-25T10:05:00",
                "status": "bogus_status",
                "channel": "organic_search",
                "currency": "USD",
                "shipping_country": "US",
                "device_type": "desktop",
                "promo_code": None,
                "discount_pct": 95.0,
                "unexpected_new_col": "variant_a",
            },
        ]
    )
    valid_df, report = validate_against_contract(
        df=df,
        dataset="orders",
        contracts_dir=test_cfg.contracts_dir,
        quarantine_dir=tmp_path / "quarantine",
        run_id="testrun12345",
        max_quarantine_rate_pct=60.0,
    )
    assert len(valid_df) == 1
    assert report.rows_quarantined == 1
    assert "unexpected_new_col" in report.extra_columns_drift
    assert "NULL_VIOLATION" in report.rule_failures
    assert "BAD_TIMESTAMP" in report.rule_failures
    assert "INVALID_ENUM" in report.rule_failures
    assert "RANGE_MAX" in report.rule_failures
    assert list((tmp_path / "quarantine" / "orders").glob("quarantine_*.jsonl"))


def test_missing_required_column_fails_contract(tmp_path: Path, test_cfg: PipelineConfig) -> None:
    df = pd.DataFrame([{"order_id": "ORD-000001", "status": "completed"}])
    valid_df, report = validate_against_contract(
        df=df,
        dataset="orders",
        contracts_dir=test_cfg.contracts_dir,
        quarantine_dir=tmp_path / "q2",
        run_id="missingcol01",
    )
    assert valid_df.empty
    assert report.status == "FAIL"
    assert len(report.missing_required_columns) > 0
