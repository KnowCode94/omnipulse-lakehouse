"""Unit tests for PII masking, hashing, and SCD Type 2 history generation."""

from __future__ import annotations

import pandas as pd

from omnipulse.transformation.silver_transformer import build_customer_scd2, hash_pii, mask_email_display


def test_pii_masking_and_deterministic_salted_hashing() -> None:
    h1 = hash_pii("Alice@Example.com", "secret-salt-1")
    h2 = hash_pii("alice@example.com ", "secret-salt-1")
    h3 = hash_pii("alice@example.com", "different-salt")
    assert h1 == h2
    assert h1 != h3
    assert len(h1) == 64
    assert mask_email_display("alice@example.com") == "al***@example.com"


def test_scd2_collapses_unchanged_rows_and_versions_tier_change() -> None:
    df = pd.DataFrame(
        [
            {
                "customer_id": "CUST-00001",
                "email": "a@example.com",
                "full_name": "Alice Test",
                "phone": "555-1111",
                "country": "US",
                "segment": "Consumer",
                "loyalty_tier": "Bronze",
                "acquisition_channel": "organic_search",
                "signup_date": "2026-01-01",
                "updated_at": "2026-01-01T10:00:00",
            },
            # Exact same tracked attributes -> should collapse!
            {
                "customer_id": "CUST-00001",
                "email": "a@example.com",
                "full_name": "Alice Test",
                "phone": "555-1111",
                "country": "US",
                "segment": "Consumer",
                "loyalty_tier": "Bronze",
                "acquisition_channel": "organic_search",
                "signup_date": "2026-01-01",
                "updated_at": "2026-01-10T10:00:00",
            },
            # Loyalty tier upgrade -> MUST emit version 2!
            {
                "customer_id": "CUST-00001",
                "email": "a@example.com",
                "full_name": "Alice Test",
                "phone": "555-1111",
                "country": "US",
                "segment": "SMB",
                "loyalty_tier": "Gold",
                "acquisition_channel": "organic_search",
                "signup_date": "2026-01-01",
                "updated_at": "2026-02-01T10:00:00",
            },
        ]
    )
    scd = build_customer_scd2(df, "unit-salt")
    assert len(scd) == 2
    assert scd["record_version"].tolist() == [1, 2]
    assert scd["is_current"].tolist() == [0, 1]
    assert scd["valid_to"].iloc[1] == "9999-12-31 23:59:59"
    assert scd["email_hash"].iloc[0] != "a@example.com"
    assert "email" not in scd.columns  # Raw plaintext email must NEVER enter Silver!
