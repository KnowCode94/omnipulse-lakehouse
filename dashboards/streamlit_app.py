"""Optional Live Multi-Page Streamlit Analytics & Governance App.

Run with:
    pip install streamlit plotly
    streamlit run dashboards/streamlit_app.py
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "warehouse" / "omnipulse.db"
SCORECARD_PATH = ROOT / "reports" / "dq_scorecard.json"

st.set_page_config(page_title="OmniPulse Lakehouse", page_icon="📊", layout="wide")
st.title("OmniPulse Lakehouse — Live BI & Data Observability")

if not DB_PATH.exists():
    st.warning("Warehouse not initialized yet. Run `python -m omnipulse.pipeline run` first.")
    st.stop()

conn = sqlite3.connect(str(DB_PATH))
page = st.sidebar.radio("Navigation", ["Executive KPIs", "Customer 360 & Cohorts", "Data Quality & Ops"])

if page == "Executive KPIs":
    kpi_df = pd.read_sql_query("SELECT * FROM mart_daily_executive_kpi ORDER BY metric_date", conn)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Net Revenue (USD)", f"${kpi_df['net_revenue_usd'].sum():,.0f}")
    c2.metric("Gross Margin (USD)", f"${kpi_df['gross_margin_usd'].sum():,.0f}")
    c3.metric("Total Orders", f"{int(kpi_df['orders_count'].sum()):,}")
    c4.metric("Avg Order Value", f"${kpi_df['net_revenue_usd'].sum() / max(1, kpi_df['orders_count'].sum()):,.2f}")

    st.subheader("Daily Net Revenue vs 7-Day Moving Average")
    st.line_chart(kpi_df.set_index("metric_date")[["net_revenue_usd", "revenue_7d_ma_usd"]])

    prod_df = pd.read_sql_query("SELECT * FROM mart_product_performance ORDER BY net_revenue_usd DESC LIMIT 15", conn)
    st.subheader("Top Products (Pareto ABC)")
    st.dataframe(prod_df, use_container_width=True)

elif page == "Customer 360 & Cohorts":
    c360 = pd.read_sql_query("SELECT * FROM mart_customer_360", conn)
    st.subheader("Churn Risk Distribution")
    st.bar_chart(c360.groupby("churn_risk_tier")["lifetime_value_usd"].sum())

    cohort = pd.read_sql_query("SELECT * FROM mart_cohort_retention", conn)
    pivot = cohort.pivot(index="cohort_month", columns="cohort_index", values="retention_pct")
    st.subheader("Monthly Cohort Retention (%)")
    st.dataframe(pivot, use_container_width=True)

else:
    if SCORECARD_PATH.exists():
        sc = json.loads(SCORECARD_PATH.read_text(encoding="utf-8"))
        st.metric("Overall Data Quality Pass Rate", f"{sc['overall_pass_rate_pct']}%")
        st.dataframe(pd.DataFrame(sc["datasets"]), use_container_width=True)
    runs = pd.read_sql_query("SELECT * FROM ops_pipeline_runs ORDER BY started_at DESC LIMIT 20", conn)
    st.subheader("Pipeline Execution Audit Log")
    st.dataframe(runs, use_container_width=True)

conn.close()
