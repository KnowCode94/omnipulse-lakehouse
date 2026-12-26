"""Silver layer transformations: deduplication, PII masking, FX normalization, referential integrity, and SCD Type 2.

Transforms validated Bronze records into clean, governed, conformed Silver tables
persisted to both the partitioned lakehouse and SQL warehouse.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Tuple

import pandas as pd

from omnipulse.config import PipelineConfig
from omnipulse.quality.contract_validator import ValidationReport, validate_against_contract
from omnipulse.storage import LakehouseStorage
from omnipulse.warehouse import SQLWarehouse


def hash_pii(value: Any, salt: str) -> str | None:
    if value is None or pd.isna(value):
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    if s.startswith("redacted_"):
        return s
    return hashlib.sha256(f"{salt}:{s}".encode("utf-8")).hexdigest()


def mask_email_display(email: Any) -> str | None:
    if email is None or pd.isna(email):
        return None
    s = str(email).strip()
    if s.startswith("REDACTED"):
        return "REDACTED"
    if "@" not in s:
        return "***"
    local, domain = s.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def mask_ip_prefix(ip: Any) -> str | None:
    if ip is None or pd.isna(ip):
        return None
    parts = str(ip).split(".")
    if len(parts) == 4:
        return f"{parts[0]}.{parts[1]}.xxx.xxx"
    return "masked"


def build_customer_scd2(customers_df: pd.DataFrame, salt: str) -> pd.DataFrame:
    """Builds a true SCD Type 2 customer history dimension with surrogate keys.

    Tracks changes to: country, segment, loyalty_tier.
    Assigns `valid_from`, `valid_to`, `is_current`, `record_version`, and deterministic `customer_sk`.
    """
    df = customers_df.copy()
    df["updated_at_ts"] = pd.to_datetime(df["updated_at"], errors="coerce")
    df["signup_date"] = pd.to_datetime(df["signup_date"], errors="coerce").dt.strftime("%Y-%m-%d")

    # Deduplicate identical CDC replays on (customer_id, updated_at)
    df = df.sort_values(["customer_id", "updated_at_ts"]).drop_duplicates(
        subset=["customer_id", "updated_at_ts"], keep="last"
    )

    # Hash PII columns and remove raw plaintext PII from Silver
    df["email_hash"] = df["email"].map(lambda x: hash_pii(x, salt))
    df["email_masked"] = df["email"].map(mask_email_display)
    df["phone_hash"] = df["phone"].map(lambda x: hash_pii(x, salt))
    df["name_masked"] = df["full_name"].map(
        lambda x: "REDACTED" if str(x).startswith("REDACTED") else (f"{str(x).split()[0][0]}***" if pd.notna(x) else None)
    )

    # Collapse consecutive versions where tracked SCD2 attributes did not change
    tracked_cols = ["country", "segment", "loyalty_tier"]
    df["_attr_sig"] = df[tracked_cols].astype(str).agg("|".join, axis=1)
    df["_prev_sig"] = df.groupby("customer_id")["_attr_sig"].shift(1)
    scd_df = df[df["_attr_sig"] != df["_prev_sig"]].copy()

    # Compute valid_from, valid_to, is_current, version
    scd_df = scd_df.sort_values(["customer_id", "updated_at_ts"]).reset_index(drop=True)
    scd_df["valid_from"] = scd_df["updated_at_ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    next_from = scd_df.groupby("customer_id")["updated_at_ts"].shift(-1)
    scd_df["valid_to"] = (next_from - pd.Timedelta(seconds=1)).dt.strftime("%Y-%m-%d %H:%M:%S").fillna("9999-12-31 23:59:59")
    scd_df["is_current"] = next_from.isna().astype(int)
    scd_df["record_version"] = scd_df.groupby("customer_id").cumcount() + 1

    # Deterministic surrogate key for idempotent re-runs
    scd_df["customer_sk"] = (
        scd_df["customer_id"].astype(str) + "_" + scd_df["record_version"].astype(str)
    ).map(lambda k: "CSK-" + hashlib.sha256(k.encode("utf-8")).hexdigest()[:12])

    return scd_df[
        [
            "customer_sk",
            "customer_id",
            "email_hash",
            "email_masked",
            "phone_hash",
            "name_masked",
            "country",
            "segment",
            "loyalty_tier",
            "acquisition_channel",
            "signup_date",
            "valid_from",
            "valid_to",
            "is_current",
            "record_version",
            "updated_at",
        ]
    ].copy()


def _attach_fx_rate(df: pd.DataFrame, date_col: str, fx_df: pd.DataFrame) -> pd.DataFrame:
    fx_clean = fx_df.copy()
    fx_clean["rate_date"] = pd.to_datetime(fx_clean["rate_date"]).dt.strftime("%Y-%m-%d")
    fx_clean["rate_to_usd"] = pd.to_numeric(fx_clean["rate_to_usd"], errors="coerce")
    fx_clean = fx_clean.drop_duplicates(subset=["rate_date", "currency"], keep="last")

    # Average fallback rate per currency for dates outside FX window
    fallback_rates = fx_clean.groupby("currency")["rate_to_usd"].mean().to_dict()

    out = df.copy()
    out["_fx_date"] = pd.to_datetime(out[date_col], errors="coerce").dt.strftime("%Y-%m-%d")
    out = out.merge(
        fx_clean.rename(columns={"rate_date": "_fx_date"}),
        on=["_fx_date", "currency"],
        how="left",
    )
    out["rate_to_usd"] = out["rate_to_usd"].fillna(out["currency"].map(fallback_rates)).fillna(1.0)
    return out.drop(columns=["_fx_date"])


def run_silver_layer(
    cfg: PipelineConfig,
    bronze_results: Dict[str, Any],
    warehouse: SQLWarehouse,
    run_id: str,
) -> Tuple[Dict[str, pd.DataFrame], Dict[str, ValidationReport]]:
    storage = LakehouseStorage(cfg.manifest_dir, cfg.preferred_format)
    max_q_rate = float(cfg.sla.get("max_quarantine_rate_pct", 10.0))

    validated: Dict[str, pd.DataFrame] = {}
    dq_reports: Dict[str, ValidationReport] = {}

    for dataset, info in bronze_results.items():
        clean_df, report = validate_against_contract(
            df=info["df"],
            dataset=dataset,
            contracts_dir=cfg.contracts_dir,
            quarantine_dir=cfg.quarantine_dir,
            run_id=run_id,
            max_quarantine_rate_pct=max_q_rate,
        )
        validated[dataset] = clean_df
        dq_reports[dataset] = report

    # 1. Silver FX Rates
    fx_silver = validated["fx_rates"][["rate_date", "currency", "rate_to_usd"]].copy()
    fx_silver["rate_to_usd"] = pd.to_numeric(fx_silver["rate_to_usd"], errors="coerce")
    fx_silver = fx_silver.drop_duplicates(subset=["rate_date", "currency"], keep="last")

    # 2. Silver Products
    prod_silver = validated["products"][
        ["product_id", "product_name", "category", "subcategory", "brand", "list_price_usd", "unit_cost_usd", "is_active", "updated_at"]
    ].copy()
    prod_silver["list_price_usd"] = pd.to_numeric(prod_silver["list_price_usd"], errors="coerce")
    prod_silver["unit_cost_usd"] = pd.to_numeric(prod_silver["unit_cost_usd"], errors="coerce")
    prod_silver["is_active"] = prod_silver["is_active"].astype(str).str.lower().isin(["true", "1", "yes"]).astype(int)
    prod_silver["unit_margin_usd"] = (prod_silver["list_price_usd"] - prod_silver["unit_cost_usd"]).round(2)
    prod_silver = prod_silver.sort_values("updated_at").drop_duplicates(subset=["product_id"], keep="last")

    # 3. Silver Customers (SCD Type 2 with PII masking)
    cust_scd2 = build_customer_scd2(validated["customers"], cfg.pii_salt)

    # 4. Silver Orders (dedup by latest updated_at, handle late arrivals)
    orders = validated["orders"].copy()
    orders["order_timestamp"] = pd.to_datetime(orders["order_timestamp"], errors="coerce")
    orders["updated_at"] = pd.to_datetime(orders["updated_at"], errors="coerce")
    orders["discount_pct"] = pd.to_numeric(orders["discount_pct"], errors="coerce").fillna(0.0)
    orders["order_date"] = orders["order_timestamp"].dt.strftime("%Y-%m-%d")
    orders["is_late_arrival"] = ((orders["updated_at"] - orders["order_timestamp"]).dt.total_seconds() > 86400 * 2).astype(int)
    # Keep canonical columns (schema drift extra cols preserved separately in Bronze)
    orders = orders.sort_values("updated_at").drop_duplicates(subset=["order_id"], keep="last")
    valid_order_ids = set(orders["order_id"].tolist())
    orders_silver = orders[
        [
            "order_id", "customer_id", "order_date", "order_timestamp", "updated_at",
            "status", "channel", "currency", "shipping_country", "device_type",
            "promo_code", "discount_pct", "is_late_arrival",
        ]
    ].copy()

    # 5. Silver Order Items (referential integrity against orders & products + FX normalization to USD)
    items = validated["order_items"].copy()
    items["quantity"] = pd.to_numeric(items["quantity"], errors="coerce").astype(int)
    items["unit_price_local"] = pd.to_numeric(items["unit_price_local"], errors="coerce")
    items["line_discount_local"] = pd.to_numeric(items["line_discount_local"], errors="coerce").fillna(0.0)
    items = items.sort_values("updated_at").drop_duplicates(subset=["order_item_id"], keep="last")

    # Quarantine orphan order items whose order_id doesn't exist in Silver orders
    orphan_mask = ~items["order_id"].isin(valid_order_ids)
    if orphan_mask.any():
        dq_reports["order_items"].rule_failures["ORPHAN_ORDER_FK"] = int(orphan_mask.sum())
        items = items.loc[~orphan_mask].copy()

    # Join currency & order_date from orders for accurate FX conversion
    items = items.merge(
        orders_silver[["order_id", "order_date", "currency", "status"]],
        on="order_id",
        how="inner",
    )
    items = _attach_fx_rate(items, "order_date", fx_silver)
    items["gross_amount_usd"] = (items["unit_price_local"] * items["quantity"] * items["rate_to_usd"]).round(2)
    items["discount_usd"] = (items["line_discount_local"] * items["rate_to_usd"]).round(2)
    items["net_line_amount_usd"] = (items["gross_amount_usd"] - items["discount_usd"]).clip(lower=0.0).round(2)

    items_silver = items[
        [
            "order_item_id", "order_id", "product_id", "order_date", "currency", "rate_to_usd",
            "quantity", "unit_price_local", "line_discount_local",
            "gross_amount_usd", "discount_usd", "net_line_amount_usd", "updated_at",
        ]
    ].copy()

    # 6. Silver Payments (FX normalization + signed net cashflow USD)
    pays = validated["payments"].copy()
    pays["payment_timestamp"] = pd.to_datetime(pays["payment_timestamp"], errors="coerce")
    pays["payment_date"] = pays["payment_timestamp"].dt.strftime("%Y-%m-%d")
    pays["amount_local"] = pd.to_numeric(pays["amount_local"], errors="coerce")
    pays["processing_fee_local"] = pd.to_numeric(pays["processing_fee_local"], errors="coerce").fillna(0.0)
    pays = pays.drop_duplicates(subset=["payment_id"], keep="last")
    pays = pays[pays["order_id"].isin(valid_order_ids)].copy()
    pays = _attach_fx_rate(pays, "payment_date", fx_silver)
    pays["amount_usd"] = (pays["amount_local"] * pays["rate_to_usd"]).round(2)
    pays["processing_fee_usd"] = (pays["processing_fee_local"] * pays["rate_to_usd"]).round(2)
    sign = pays["payment_type"].map({"charge": 1.0, "refund": -1.0, "chargeback": -1.0}).fillna(1.0)
    pays["signed_amount_usd"] = (pays["amount_usd"] * sign).round(2)

    payments_silver = pays[
        [
            "payment_id", "order_id", "payment_date", "payment_timestamp",
            "payment_method", "payment_type", "currency", "rate_to_usd",
            "amount_local", "amount_usd", "processing_fee_usd", "signed_amount_usd", "payment_status",
        ]
    ].copy()

    # 7. Silver Clickstream (mask IP PII + dedup)
    clicks = validated["clickstream"].copy()
    clicks["event_timestamp"] = pd.to_datetime(clicks["event_timestamp"], errors="coerce")
    clicks["event_date"] = clicks["event_timestamp"].dt.strftime("%Y-%m-%d")
    clicks["ip_masked"] = clicks["ip_address"].map(mask_ip_prefix)
    clicks = clicks.drop_duplicates(subset=["event_id"], keep="last")
    clickstream_silver = clicks[
        [
            "event_id", "session_id", "customer_id", "event_date", "event_timestamp",
            "event_type", "channel", "device_type", "product_id", "ip_masked",
        ]
    ].copy()

    silver_tables = {
        "silver_fx_rates": (fx_silver, None),
        "silver_products": (prod_silver, None),
        "silver_customers_scd2": (cust_scd2, None),
        "silver_orders": (orders_silver, "order_date"),
        "silver_order_items": (items_silver, "order_date"),
        "silver_payments": (payments_silver, "payment_date"),
        "silver_clickstream": (clickstream_silver, "event_date"),
    }

    out_dfs: Dict[str, pd.DataFrame] = {}
    for tbl_name, (sdf, part_col) in silver_tables.items():
        storage.write_partitioned(
            df=sdf,
            table_dir=cfg.silver_dir / tbl_name,
            partition_col=part_col,
            run_id=run_id,
            layer="silver",
            table_name=tbl_name,
            mode="overwrite",
        )
        warehouse.write_dataframe(sdf, tbl_name, if_exists="replace")
        out_dfs[tbl_name] = sdf

    return out_dfs, dq_reports
