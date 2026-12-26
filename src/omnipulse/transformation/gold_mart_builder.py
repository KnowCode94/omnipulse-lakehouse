"""Gold layer Kimball Star Schema builder, 5 Analytical Marts & Bronze-Silver-Gold financial reconciliation."""

from __future__ import annotations

from typing import Any, Dict, Tuple

import pandas as pd

from omnipulse.config import PipelineConfig
from omnipulse.storage import LakehouseStorage
from omnipulse.warehouse import SQLWarehouse


def _point_in_time_customer_sk(orders_df: pd.DataFrame, dim_customer: pd.DataFrame) -> pd.Series:
    """Assigns the exact historical SCD Type 2 `customer_sk` active at `order_timestamp`.

    Classic Senior DE pattern: avoids accidentally attributing past orders to a customer's
    *current* loyalty tier or segment (prevents look-ahead bias in analytics!).
    """
    dim = dim_customer[["customer_id", "customer_sk", "valid_from", "valid_to", "is_current"]].copy()
    dim["vf_ts"] = pd.to_datetime(dim["valid_from"], errors="coerce")
    # Pandas datetime64[ns] caps at year 2262; treat open-ended SCD2 '9999-12-31' as Timestamp.max
    dim["vt_ts"] = pd.to_datetime(dim["valid_to"], errors="coerce").fillna(pd.Timestamp.max)

    merged = orders_df[["order_id", "customer_id", "order_timestamp"]].copy()
    merged["ord_ts"] = pd.to_datetime(merged["order_timestamp"])

    joined = merged.merge(dim, on="customer_id", how="left")
    in_window = (joined["ord_ts"] >= joined["vf_ts"]) & (joined["ord_ts"] <= joined["vt_ts"])
    matched = joined.loc[in_window, ["order_id", "customer_sk"]].drop_duplicates(subset=["order_id"], keep="last")

    # Fallback to earliest/current SK if order arrived slightly before first SCD2 record
    fallback_curr = (
        dim.sort_values(["customer_id", "vf_ts"])
        .drop_duplicates(subset=["customer_id"], keep="first")[["customer_id", "customer_sk"]]
        .rename(columns={"customer_sk": "fallback_sk"})
    )
    res = merged[["order_id", "customer_id"]].merge(matched, on="order_id", how="left").merge(
        fallback_curr, on="customer_id", how="left"
    )
    res["customer_sk"] = res["customer_sk"].fillna(res["fallback_sk"]).fillna("CSK-UNKNOWN")
    return res.set_index("order_id")["customer_sk"]


def run_gold_layer(
    cfg: PipelineConfig,
    silver_dfs: Dict[str, pd.DataFrame],
    warehouse: SQLWarehouse,
    run_id: str,
) -> Tuple[Dict[str, pd.DataFrame], Dict[str, Any]]:
    storage = LakehouseStorage(cfg.manifest_dir, cfg.preferred_format)

    cust_scd2 = silver_dfs["silver_customers_scd2"]
    products = silver_dfs["silver_products"]
    orders = silver_dfs["silver_orders"]
    items = silver_dfs["silver_order_items"]
    payments = silver_dfs["silver_payments"]
    clicks = silver_dfs["silver_clickstream"]

    # ---- DIMENSIONS ----
    dim_customer = cust_scd2.copy()
    dim_product = products.copy()

    # dim_date spine
    min_d = pd.to_datetime(orders["order_date"]).min()
    max_d = pd.to_datetime(orders["order_date"]).max()
    date_range = pd.date_range(min_d, max_d, freq="D")
    dim_date = pd.DataFrame({"full_date": date_range})
    dim_date["date_key"] = dim_date["full_date"].dt.strftime("%Y%m%d").astype(int)
    dim_date["date_str"] = dim_date["full_date"].dt.strftime("%Y-%m-%d")
    dim_date["year"] = dim_date["full_date"].dt.year
    dim_date["quarter"] = "Q" + dim_date["full_date"].dt.quarter.astype(str)
    dim_date["month"] = dim_date["full_date"].dt.month
    dim_date["month_name"] = dim_date["full_date"].dt.strftime("%b")
    dim_date["year_month"] = dim_date["full_date"].dt.strftime("%Y-%m")
    dim_date["week_of_year"] = dim_date["full_date"].dt.isocalendar().week.astype(int)
    dim_date["day_name"] = dim_date["full_date"].dt.strftime("%a")
    dim_date["is_weekend"] = (dim_date["full_date"].dt.dayofweek >= 5).astype(int)
    dim_date = dim_date.drop(columns=["full_date"])

    # dim_channel
    dim_channel = pd.DataFrame(
        [
            {"channel": "organic_search", "channel_group": "Organic", "is_paid": 0},
            {"channel": "direct", "channel_group": "Organic", "is_paid": 0},
            {"channel": "referral", "channel_group": "Organic", "is_paid": 0},
            {"channel": "email", "channel_group": "Owned CRM", "is_paid": 0},
            {"channel": "paid_social", "channel_group": "Paid Media", "is_paid": 1},
            {"channel": "affiliate", "channel_group": "Paid Media", "is_paid": 1},
        ]
    )

    # ---- FACTS ----
    pit_sk_map = _point_in_time_customer_sk(orders, dim_customer)

    ord_meta = orders[
        [
            "order_id", "customer_id", "order_date", "order_timestamp", "status",
            "channel", "shipping_country", "device_type", "promo_code", "discount_pct", "is_late_arrival",
        ]
    ].copy()
    ord_meta["customer_sk"] = ord_meta["order_id"].map(pit_sk_map)

    fact_orders = items.merge(ord_meta.drop(columns=["order_date"]), on="order_id", how="inner").merge(
        dim_product[["product_id", "unit_cost_usd", "category"]], on="product_id", how="left"
    )
    fact_orders["date_key"] = pd.to_datetime(fact_orders["order_date"]).dt.strftime("%Y%m%d").astype(int)
    fact_orders["cogs_usd"] = (fact_orders["unit_cost_usd"].fillna(0.0) * fact_orders["quantity"]).round(2)
    fact_orders["net_revenue_usd"] = fact_orders["net_line_amount_usd"]
    fact_orders["gross_margin_usd"] = (fact_orders["net_revenue_usd"] - fact_orders["cogs_usd"]).round(2)
    fact_orders = fact_orders[
        [
            "order_item_id", "order_id", "date_key", "order_date", "customer_sk", "customer_id",
            "product_id", "category", "channel", "shipping_country", "device_type", "status",
            "quantity", "currency", "gross_amount_usd", "discount_usd", "net_revenue_usd",
            "cogs_usd", "gross_margin_usd", "is_late_arrival",
        ]
    ].copy()

    # fact_payments
    fact_payments = payments.merge(
        orders[["order_id", "customer_id", "channel", "shipping_country"]], on="order_id", how="left"
    )
    fact_payments["date_key"] = pd.to_datetime(fact_payments["payment_date"]).dt.strftime("%Y%m%d").astype(int)

    # fact_clickstream_sessions (session-level funnel aggregation)
    clicks_evt = clicks.copy()
    clicks_evt["has_page_view"] = (clicks_evt["event_type"] == "page_view").astype(int)
    clicks_evt["has_product_view"] = (clicks_evt["event_type"] == "product_view").astype(int)
    clicks_evt["has_add_to_cart"] = (clicks_evt["event_type"] == "add_to_cart").astype(int)
    clicks_evt["has_checkout"] = (clicks_evt["event_type"] == "checkout_start").astype(int)
    clicks_evt["has_purchase"] = (clicks_evt["event_type"] == "purchase").astype(int)

    fact_sessions = (
        clicks_evt.groupby("session_id", as_index=False)
        .agg(
            session_date=("event_date", "min"),
            customer_id=("customer_id", "first"),
            channel=("channel", "first"),
            device_type=("device_type", "first"),
            events_count=("event_id", "count"),
            session_start=("event_timestamp", "min"),
            session_end=("event_timestamp", "max"),
            reached_page_view=("has_page_view", "max"),
            reached_product_view=("has_product_view", "max"),
            reached_add_to_cart=("has_add_to_cart", "max"),
            reached_checkout=("has_checkout", "max"),
            reached_purchase=("has_purchase", "max"),
        )
    )
    fact_sessions["session_duration_sec"] = (
        (pd.to_datetime(fact_sessions["session_end"]) - pd.to_datetime(fact_sessions["session_start"]))
        .dt.total_seconds()
        .fillna(0.0)
        .round(0)
        .astype(int)
    )

    # ---- GOLD ANALYTICAL MARTS ----
    # 1. mart_daily_executive_kpi
    valid_fo = fact_orders[fact_orders["status"].isin(["completed", "returned"])].copy()
    daily_ord = (
        valid_fo.groupby("order_date", as_index=False)
        .agg(
            gmv_usd=("gross_amount_usd", "sum"),
            net_revenue_usd=("net_revenue_usd", "sum"),
            gross_margin_usd=("gross_margin_usd", "sum"),
            total_units=("quantity", "sum"),
            orders_count=("order_id", "nunique"),
            active_buyers=("customer_id", "nunique"),
        )
        .rename(columns={"order_date": "metric_date"})
    )
    daily_pay = (
        fact_payments[fact_payments["payment_status"] == "settled"]
        .assign(
            refund_usd=lambda d: d["amount_usd"].where(d["payment_type"].isin(["refund", "chargeback"]), 0.0),
            charge_usd=lambda d: d["amount_usd"].where(d["payment_type"] == "charge", 0.0),
        )
        .groupby("payment_date", as_index=False)
        .agg(
            settled_cash_in_usd=("charge_usd", "sum"),
            refunds_usd=("refund_usd", "sum"),
            processing_fees_usd=("processing_fee_usd", "sum"),
            net_cashflow_usd=("signed_amount_usd", "sum"),
        )
        .rename(columns={"payment_date": "metric_date"})
    )
    daily_ses = (
        fact_sessions.groupby("session_date", as_index=False)
        .agg(
            sessions_count=("session_id", "nunique"),
            purchased_sessions=("reached_purchase", "sum"),
        )
        .rename(columns={"session_date": "metric_date"})
    )

    mart_exec = (
        daily_ord.merge(daily_pay, on="metric_date", how="outer")
        .merge(daily_ses, on="metric_date", how="left")
        .fillna(0.0)
        .sort_values("metric_date")
        .reset_index(drop=True)
    )
    mart_exec["aov_usd"] = (mart_exec["net_revenue_usd"] / mart_exec["orders_count"].replace(0, pd.NA)).fillna(0.0).round(2)
    mart_exec["refund_rate_pct"] = (
        (mart_exec["refunds_usd"] / mart_exec["settled_cash_in_usd"].replace(0, pd.NA)).fillna(0.0) * 100.0
    ).round(2)
    mart_exec["conversion_rate_pct"] = (
        (mart_exec["purchased_sessions"] / mart_exec["sessions_count"].replace(0, pd.NA)).fillna(0.0) * 100.0
    ).round(2)
    mart_exec["revenue_7d_ma_usd"] = mart_exec["net_revenue_usd"].rolling(7, min_periods=1).mean().round(2)
    for col in ("gmv_usd", "net_revenue_usd", "gross_margin_usd", "settled_cash_in_usd", "refunds_usd", "processing_fees_usd", "net_cashflow_usd"):
        mart_exec[col] = mart_exec[col].round(2)

    # 2. mart_customer_360 (LTV, RFM, Churn Risk)
    ref_date = pd.to_datetime(fact_orders["order_date"]).max()
    curr_cust = dim_customer[dim_customer["is_current"] == 1][
        ["customer_id", "customer_sk", "email_masked", "country", "segment", "loyalty_tier", "acquisition_channel", "signup_date"]
    ].copy()
    c_agg = (
        fact_orders[fact_orders["status"] == "completed"]
        .groupby("customer_id", as_index=False)
        .agg(
            total_orders=("order_id", "nunique"),
            total_units=("quantity", "sum"),
            lifetime_value_usd=("net_revenue_usd", "sum"),
            lifetime_margin_usd=("gross_margin_usd", "sum"),
            first_order_date=("order_date", "min"),
            last_order_date=("order_date", "max"),
        )
    )
    mart_c360 = curr_cust.merge(c_agg, on="customer_id", how="left")
    mart_c360["total_orders"] = mart_c360["total_orders"].fillna(0).astype(int)
    mart_c360["total_units"] = mart_c360["total_units"].fillna(0).astype(int)
    mart_c360["lifetime_value_usd"] = mart_c360["lifetime_value_usd"].fillna(0.0).round(2)
    mart_c360["lifetime_margin_usd"] = mart_c360["lifetime_margin_usd"].fillna(0.0).round(2)
    mart_c360["recency_days"] = (
        (ref_date - pd.to_datetime(mart_c360["last_order_date"])).dt.days.fillna(999).astype(int)
    )
    mart_c360["churn_risk_tier"] = mart_c360["recency_days"].map(
        lambda d: "Never Purchased" if d >= 999 else ("High" if d > 60 else ("Medium" if d > 30 else "Low"))
    )

    # 3. mart_product_performance (Pareto ABC Classification)
    prod_agg = (
        fact_orders[fact_orders["status"].isin(["completed", "returned"])]
        .assign(returned_units=lambda d: d["quantity"].where(d["status"] == "returned", 0))
        .groupby("product_id", as_index=False)
        .agg(
            units_sold=("quantity", "sum"),
            returned_units=("returned_units", "sum"),
            orders_count=("order_id", "nunique"),
            net_revenue_usd=("net_revenue_usd", "sum"),
            gross_margin_usd=("gross_margin_usd", "sum"),
        )
    )
    mart_prod = dim_product[["product_id", "product_name", "category", "subcategory", "brand", "list_price_usd", "unit_cost_usd"]].merge(
        prod_agg, on="product_id", how="left"
    ).fillna(0.0)
    mart_prod["return_rate_pct"] = (
        (mart_prod["returned_units"] / mart_prod["units_sold"].replace(0, pd.NA)).fillna(0.0) * 100.0
    ).round(2)
    mart_prod["margin_pct"] = (
        (mart_prod["gross_margin_usd"] / mart_prod["net_revenue_usd"].replace(0, pd.NA)).fillna(0.0) * 100.0
    ).round(2)
    mart_prod = mart_prod.sort_values("net_revenue_usd", ascending=False).reset_index(drop=True)
    total_prod_rev = mart_prod["net_revenue_usd"].sum() or 1.0
    mart_prod["cum_rev_share_pct"] = (mart_prod["net_revenue_usd"].cumsum() / total_prod_rev * 100.0).round(2)
    mart_prod["abc_class"] = mart_prod["cum_rev_share_pct"].map(
        lambda s: "A" if s <= 80.0 else ("B" if s <= 95.0 else "C")
    )

    # 4. mart_cohort_retention (Monthly Acquisition Cohort Matrix)
    comp = fact_orders[fact_orders["status"] == "completed"][["customer_id", "order_date"]].copy()
    comp["order_month"] = pd.to_datetime(comp["order_date"]).dt.to_period("M")
    first_m = comp.groupby("customer_id")["order_month"].min().rename("cohort_month")
    comp = comp.merge(first_m, on="customer_id")
    comp["cohort_index"] = (comp["order_month"] - comp["cohort_month"]).apply(lambda p: p.n)
    cohort_counts = (
        comp.groupby(["cohort_month", "cohort_index"])["customer_id"]
        .nunique()
        .reset_index(name="active_customers")
    )
    cohort_sizes = cohort_counts[cohort_counts["cohort_index"] == 0][["cohort_month", "active_customers"]].rename(
        columns={"active_customers": "cohort_size"}
    )
    mart_cohort = cohort_counts.merge(cohort_sizes, on="cohort_month")
    mart_cohort["retention_pct"] = (mart_cohort["active_customers"] / mart_cohort["cohort_size"] * 100.0).round(1)
    mart_cohort["cohort_month"] = mart_cohort["cohort_month"].astype(str)

    # 5. mart_funnel_conversion (Channel x Device)
    mart_funnel = (
        fact_sessions.groupby(["channel", "device_type"], as_index=False)
        .agg(
            sessions=("session_id", "nunique"),
            product_views=("reached_product_view", "sum"),
            add_to_carts=("reached_add_to_cart", "sum"),
            checkouts=("reached_checkout", "sum"),
            purchases=("reached_purchase", "sum"),
            avg_duration_sec=("session_duration_sec", "mean"),
        )
    )
    mart_funnel["avg_duration_sec"] = mart_funnel["avg_duration_sec"].round(1)
    mart_funnel["overall_cvr_pct"] = (mart_funnel["purchases"] / mart_funnel["sessions"].replace(0, pd.NA) * 100.0).fillna(0.0).round(2)

    gold_tables: Dict[str, Tuple[pd.DataFrame, str | None]] = {
        "dim_customer": (dim_customer, None),
        "dim_product": (dim_product, None),
        "dim_date": (dim_date, None),
        "dim_channel": (dim_channel, None),
        "fact_orders": (fact_orders, "order_date"),
        "fact_payments": (fact_payments, "payment_date"),
        "fact_clickstream_sessions": (fact_sessions, "session_date"),
        "mart_daily_executive_kpi": (mart_exec, None),
        "mart_customer_360": (mart_c360, None),
        "mart_product_performance": (mart_prod, None),
        "mart_cohort_retention": (mart_cohort, None),
        "mart_funnel_conversion": (mart_funnel, None),
    }

    out_dfs: Dict[str, pd.DataFrame] = {}
    for tbl_name, (gdf, part_col) in gold_tables.items():
        storage.write_partitioned(
            df=gdf,
            table_dir=cfg.gold_dir / tbl_name,
            partition_col=part_col,
            run_id=run_id,
            layer="gold",
            table_name=tbl_name,
            mode="overwrite",
        )
        warehouse.write_dataframe(gdf, tbl_name, if_exists="replace")
        out_dfs[tbl_name] = gdf

    # ---- SILVER-TO-GOLD REVENUE RECONCILIATION ----
    silver_net = round(float(items["net_line_amount_usd"].sum()), 2)
    gold_net = round(float(fact_orders["net_revenue_usd"].sum()), 2)
    diff_usd = round(abs(silver_net - gold_net), 2)
    tolerance = float(cfg.sla.get("reconciliation_tolerance_usd", 0.05))
    reconciliation = {
        "silver_order_items_net_usd": silver_net,
        "gold_fact_orders_net_usd": gold_net,
        "delta_usd": diff_usd,
        "tolerance_usd": tolerance,
        "status": "PASS" if diff_usd <= tolerance else "FAIL",
        "scd2_total_rows": int(len(dim_customer)),
        "scd2_unique_customers": int(dim_customer["customer_id"].nunique()),
        "scd2_customers_with_history": int((dim_customer.groupby("customer_id").size() > 1).sum()),
    }

    return out_dfs, reconciliation
