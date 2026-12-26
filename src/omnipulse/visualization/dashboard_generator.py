"""Self-contained interactive HTML5 Executive, Governance & Observability Dashboard generator.

Requires ZERO external CDN or web server — embeds live Gold Mart, DQ Scorecard,
Quarantine Breakdown, Ops Audit History, and Lineage DAG JSON directly into a
polished dark-mode portal ready to open locally or host on GitHub Pages.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from omnipulse.warehouse import SQLWarehouse


def _safe_records(warehouse: SQLWarehouse, sql: str) -> list:
    try:
        df = warehouse.query_df(sql)
        return json.loads(df.to_json(orient="records"))
    except Exception:
        return []


def generate_html_dashboard(
    warehouse: SQLWarehouse,
    reports_dir: Path,
    governance_dir: Path,
) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)

    exec_kpi = _safe_records(
        warehouse,
        "SELECT * FROM mart_daily_executive_kpi ORDER BY metric_date ASC",
    )
    summary_rows = _safe_records(
        warehouse,
        """
        SELECT
            ROUND(SUM(gmv_usd), 2) AS total_gmv,
            ROUND(SUM(net_revenue_usd), 2) AS total_net_rev,
            ROUND(SUM(gross_margin_usd), 2) AS total_margin,
            SUM(orders_count) AS total_orders,
            ROUND(SUM(net_revenue_usd) / NULLIF(SUM(orders_count), 0), 2) AS overall_aov,
            ROUND(SUM(refunds_usd) / NULLIF(SUM(settled_cash_in_usd), 0) * 100.0, 2) AS refund_rate_pct,
            ROUND(SUM(purchased_sessions) * 1.0 / NULLIF(SUM(sessions_count), 0) * 100.0, 2) AS cvr_pct,
            SUM(sessions_count) AS total_sessions
        FROM mart_daily_executive_kpi
        """,
    )
    summary = summary_rows[0] if summary_rows else {}

    category_rev = _safe_records(
        warehouse,
        """
        SELECT category,
               ROUND(SUM(net_revenue_usd), 2) AS net_revenue_usd,
               ROUND(SUM(gross_margin_usd), 2) AS gross_margin_usd,
               SUM(quantity) AS units_sold
        FROM fact_orders
        WHERE status IN ('completed', 'returned')
        GROUP BY category
        ORDER BY net_revenue_usd DESC
        """,
    )
    channel_rev = _safe_records(
        warehouse,
        """
        SELECT channel,
               ROUND(SUM(net_revenue_usd), 2) AS net_revenue_usd,
               COUNT(DISTINCT order_id) AS orders_count
        FROM fact_orders
        WHERE status IN ('completed', 'returned')
        GROUP BY channel
        ORDER BY net_revenue_usd DESC
        """,
    )
    country_rev = _safe_records(
        warehouse,
        """
        SELECT shipping_country AS country,
               ROUND(SUM(net_revenue_usd), 2) AS net_revenue_usd,
               COUNT(DISTINCT customer_id) AS buyers
        FROM fact_orders
        WHERE status IN ('completed', 'returned')
        GROUP BY shipping_country
        ORDER BY net_revenue_usd DESC
        """,
    )
    top_products = _safe_records(
        warehouse,
        """
        SELECT product_id, product_name, category, abc_class, units_sold,
               ROUND(net_revenue_usd, 2) AS net_revenue_usd,
               margin_pct, return_rate_pct
        FROM mart_product_performance
        ORDER BY net_revenue_usd DESC
        LIMIT 12
        """,
    )
    cohort = _safe_records(
        warehouse,
        "SELECT cohort_month, cohort_index, retention_pct, cohort_size FROM mart_cohort_retention ORDER BY cohort_month, cohort_index",
    )
    funnel = _safe_records(
        warehouse,
        """
        SELECT SUM(sessions) AS sessions,
               SUM(product_views) AS product_views,
               SUM(add_to_carts) AS add_to_carts,
               SUM(checkouts) AS checkouts,
               SUM(purchases) AS purchases
        FROM mart_funnel_conversion
        """,
    )
    churn_dist = _safe_records(
        warehouse,
        """
        SELECT churn_risk_tier, COUNT(*) AS customers, ROUND(SUM(lifetime_value_usd), 2) AS total_ltv
        FROM mart_customer_360
        GROUP BY churn_risk_tier
        ORDER BY total_ltv DESC
        """,
    )
    scd_stats = _safe_records(
        warehouse,
        """
        SELECT loyalty_tier, COUNT(*) AS active_customers
        FROM dim_customer
        WHERE is_current = 1
        GROUP BY loyalty_tier
        ORDER BY active_customers DESC
        """,
    )
    ops_runs = _safe_records(
        warehouse,
        "SELECT * FROM ops_pipeline_runs ORDER BY started_at DESC LIMIT 10",
    )
    dq_scorecard_path = reports_dir / "dq_scorecard.json"
    dq_scorecard: Dict[str, Any] = (
        json.loads(dq_scorecard_path.read_text(encoding="utf-8")) if dq_scorecard_path.exists() else {}
    )
    lineage_path = governance_dir / "lineage.json"
    lineage: Dict[str, Any] = (
        json.loads(lineage_path.read_text(encoding="utf-8")) if lineage_path.exists() else {"nodes": [], "edges": [], "column_lineage": []}
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "backend": warehouse.backend,
        "summary": summary,
        "exec_kpi": exec_kpi[-90:],
        "category_rev": category_rev,
        "channel_rev": channel_rev,
        "country_rev": country_rev,
        "top_products": top_products,
        "cohort": cohort,
        "funnel": funnel[0] if funnel else {},
        "churn_dist": churn_dist,
        "scd_stats": scd_stats,
        "ops_runs": ops_runs,
        "dq_scorecard": dq_scorecard,
        "lineage": lineage,
    }

    html = _HTML_TEMPLATE.replace("__DATA_PAYLOAD__", json.dumps(payload))
    out_file = reports_dir / "dashboard.html"
    out_file.write_text(html, encoding="utf-8")
    return out_file


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>OmniPulse Lakehouse — Executive & Data Observability Portal</title>
<style>
  :root {
    --bg: #0b1020;
    --surface: #131a2e;
    --surface-2: #1b2440;
    --border: #283459;
    --text: #e8eefc;
    --muted: #93a3c8;
    --accent: #38bdf8;
    --accent-2: #818cf8;
    --green: #34d399;
    --amber: #fbbf24;
    --red: #f87171;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    background: radial-gradient(circle at top right, #162142 0%, var(--bg) 52%);
    color: var(--text);
    line-height: 1.5;
    padding: 24px;
  }
  .container { max-width: 1420px; margin: 0 auto; }
  header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 16px; padding-bottom: 20px; border-bottom: 1px solid var(--border); margin-bottom: 20px;
  }
  .brand h1 { font-size: 1.55rem; font-weight: 700; letter-spacing: -0.02em; }
  .brand p { color: var(--muted); font-size: 0.9rem; margin-top: 2px; }
  .badges { display: flex; gap: 8px; flex-wrap: wrap; }
  .badge {
    font-size: 0.75rem; font-weight: 600; padding: 5px 11px; border-radius: 999px;
    background: var(--surface-2); border: 1px solid var(--border); color: var(--accent);
  }
  .badge.ok { color: var(--green); border-color: rgba(52,211,153,0.4); }
  .tabs { display: flex; gap: 8px; margin-bottom: 20px; flex-wrap: wrap; }
  .tab-btn {
    background: var(--surface); color: var(--muted); border: 1px solid var(--border);
    padding: 9px 18px; border-radius: 10px; font-weight: 600; font-size: 0.88rem;
    cursor: pointer; transition: all 0.15s ease;
  }
  .tab-btn:hover { color: var(--text); border-color: var(--accent); }
  .tab-btn.active { background: linear-gradient(135deg, #0284c7, #6366f1); color: #fff; border-color: transparent; }
  .tab-panel { display: none; }
  .tab-panel.active { display: block; }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 20px; }
  .card {
    background: rgba(19, 26, 46, 0.92); border: 1px solid var(--border);
    border-radius: 14px; padding: 18px; box-shadow: 0 8px 24px rgba(0,0,0,0.22);
  }
  .kpi-label { font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }
  .kpi-val { font-size: 1.65rem; font-weight: 700; margin-top: 6px; }
  .kpi-sub { font-size: 0.78rem; color: var(--green); margin-top: 4px; }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; margin-bottom: 18px; }
  .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; margin-bottom: 18px; }
  .card h3 { font-size: 0.98rem; margin-bottom: 12px; color: #dbe7ff; display: flex; justify-content: space-between; align-items: center; }
  .card h3 span { font-size: 0.74rem; color: var(--muted); font-weight: 500; }
  table { width: 100%; border-collapse: collapse; font-size: 0.83rem; }
  th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid rgba(40,52,89,0.7); }
  th { color: var(--muted); font-weight: 600; font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; }
  tr:hover td { background: rgba(56,189,248,0.05); }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; }
  .pill.PASS { background: rgba(52,211,153,0.16); color: var(--green); }
  .pill.WARN { background: rgba(251,191,36,0.18); color: var(--amber); }
  .pill.FAIL { background: rgba(248,113,113,0.2); color: var(--red); }
  .pill.A { background: rgba(52,211,153,0.16); color: var(--green); }
  .pill.B { background: rgba(56,189,248,0.16); color: var(--accent); }
  .pill.C { background: rgba(148,163,184,0.18); color: var(--muted); }
  .bar-row { display: grid; grid-template-columns: 140px 1fr 90px; align-items: center; gap: 10px; margin-bottom: 10px; font-size: 0.83rem; }
  .bar-track { height: 12px; background: var(--surface-2); border-radius: 999px; overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--accent), var(--accent-2)); }
  .heatmap td { text-align: center; font-weight: 600; font-size: 0.78rem; border: 2px solid var(--surface); border-radius: 4px; }
  .lineage-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
  .layer-col { background: var(--surface-2); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
  .layer-col h4 { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--accent); margin-bottom: 10px; }
  .node-chip { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 6px 9px; font-size: 0.78rem; margin-bottom: 7px; font-family: ui-monospace, SFMono-Regular, monospace; }
  .footer { margin-top: 24px; padding-top: 14px; border-top: 1px solid var(--border); color: var(--muted); font-size: 0.78rem; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
  svg.chart { width: 100%; height: 260px; display: block; }
  .tooltip-note { font-size: 0.75rem; color: var(--muted); margin-top: 6px; }
</style>
</head>
<body>
<div class="container">
  <header>
    <div class="brand">
      <h1>OmniPulse Lakehouse — Analytics & Governance Portal</h1>
      <p>Medallion Architecture (Bronze &rarr; Silver &rarr; Gold) &bull; Kimball Star Schema &bull; SCD Type 2 &bull; Data Contracts &bull; GDPR Compliance</p>
    </div>
    <div class="badges" id="headerBadges"></div>
  </header>

  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('exec', this)">Executive KPIs</button>
    <button class="tab-btn" onclick="switchTab('customer', this)">Customers, Cohort & Funnel</button>
    <button class="tab-btn" onclick="switchTab('quality', this)">Data Quality & Quarantine</button>
    <button class="tab-btn" onclick="switchTab('lineage', this)">Lineage & Ops Audit</button>
  </div>

  <!-- TAB 1: EXECUTIVE -->
  <section id="tab-exec" class="tab-panel active">
    <div class="kpi-grid" id="kpiCards"></div>
    <div class="card" style="margin-bottom:18px;">
      <h3>Net Revenue Trend & 7-Day Moving Average (Last 90 Days) <span>USD</span></h3>
      <svg id="revChart" class="chart" viewBox="0 0 960 260"></svg>
      <div class="tooltip-note">Cyan line: Daily Net Revenue &bull; Indigo line: 7-Day Moving Average</div>
    </div>
    <div class="grid-3">
      <div class="card"><h3>Revenue by Category <span>USD</span></h3><div id="catBars"></div></div>
      <div class="card"><h3>Revenue by Channel <span>USD</span></h3><div id="chanBars"></div></div>
      <div class="card"><h3>Revenue by Country <span>USD</span></h3><div id="countryBars"></div></div>
    </div>
    <div class="card">
      <h3>Top 12 Products — ABC Pareto Performance <span>mart_product_performance</span></h3>
      <table id="prodTable"></table>
    </div>
  </section>

  <!-- TAB 2: CUSTOMER / COHORT / FUNNEL -->
  <section id="tab-customer" class="tab-panel">
    <div class="grid-2">
      <div class="card"><h3>Clickstream Conversion Funnel <span>fact_clickstream_sessions</span></h3><div id="funnelBars"></div></div>
      <div class="card"><h3>Customer 360 Churn Risk & LTV <span>mart_customer_360</span></h3><div id="churnBars"></div></div>
    </div>
    <div class="grid-2">
      <div class="card"><h3>Active Loyalty Tiers (SCD2 Current) <span>dim_customer</span></h3><div id="tierBars"></div></div>
      <div class="card">
        <h3>SCD Type 2 Reconciliation Snapshot <span>Point-in-Time Joins</span></h3>
        <div id="scdSummary"></div>
      </div>
    </div>
    <div class="card">
      <h3>Monthly Acquisition Cohort Retention (%) <span>mart_cohort_retention</span></h3>
      <div style="overflow-x:auto;"><table class="heatmap" id="cohortTable"></table></div>
    </div>
  </section>

  <!-- TAB 3: DATA QUALITY -->
  <section id="tab-quality" class="tab-panel">
    <div class="kpi-grid" id="dqKpis"></div>
    <div class="card" style="margin-bottom:18px;">
      <h3>Contract Validation Scorecard by Dataset <span>contracts/*.yml</span></h3>
      <div style="overflow-x:auto;"><table id="dqTable"></table></div>
    </div>
    <div class="card">
      <h3>Rule Failure Taxonomy (Quarantined / DLQ Events) <span>data/quarantine/</span></h3>
      <div id="ruleBars"></div>
    </div>
  </section>

  <!-- TAB 4: LINEAGE & OPS -->
  <section id="tab-lineage" class="tab-panel">
    <div class="card" style="margin-bottom:18px;">
      <h3>End-to-End Medallion Lineage DAG <span>governance/lineage.json</span></h3>
      <div class="lineage-grid" id="lineageCols"></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Column-Level Transformation Lineage</h3>
        <div style="overflow-x:auto;"><table id="colLineageTable"></table></div>
      </div>
      <div class="card">
        <h3>Pipeline Execution Audit Log <span>ops_pipeline_runs</span></h3>
        <div style="overflow-x:auto;"><table id="opsTable"></table></div>
      </div>
    </div>
  </section>

  <div class="footer">
    <span id="footerLeft">OmniPulse Lakehouse v1.0.0</span>
    <span id="footerRight"></span>
  </div>
</div>

<script>
const DATA = __DATA_PAYLOAD__;
const fmtUSD = (v) => '$' + Number(v || 0).toLocaleString('en-US', {maximumFractionDigits: 0});
const fmtNum = (v) => Number(v || 0).toLocaleString('en-US');

function switchTab(id, btn) {
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
}

function renderBars(elId, rows, labelKey, valKey, fmtFn, colorGrad) {
  const el = document.getElementById(elId);
  if (!rows || !rows.length) { el.innerHTML = '<p style="color:var(--muted)">No data</p>'; return; }
  const maxVal = Math.max(...rows.map(r => Number(r[valKey] || 0)), 1);
  el.innerHTML = rows.map(r => {
    const val = Number(r[valKey] || 0);
    const pct = Math.max(2, (val / maxVal) * 100);
    const bg = colorGrad ? `background:${colorGrad};` : '';
    return `<div class="bar-row">
      <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${r[labelKey]}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%;${bg}"></div></div>
      <div class="num" style="font-weight:600;">${fmtFn(val)}</div>
    </div>`;
  }).join('');
}

function renderRevenueLine() {
  const svg = document.getElementById('revChart');
  const rows = DATA.exec_kpi || [];
  if (!rows.length) return;
  const W = 960, H = 260, P = 42;
  const maxY = Math.max(...rows.map(r => Math.max(Number(r.net_revenue_usd||0), Number(r.revenue_7d_ma_usd||0))), 1);
  const x = (i) => P + (i / Math.max(1, rows.length - 1)) * (W - P * 2);
  const y = (v) => (H - P) - (v / maxY) * (H - P * 2);

  let grid = '';
  for (let i = 0; i <= 4; i++) {
    const gy = P + (i / 4) * (H - P * 2);
    const gv = maxY * (1 - i / 4);
    grid += `<line x1="${P}" y1="${gy}" x2="${W-P}" y2="${gy}" stroke="#253154" stroke-dasharray="4 4"/>`;
    grid += `<text x="4" y="${gy+4}" fill="#8ea0c7" font-size="11">${fmtUSD(gv)}</text>`;
  }
  const revPts = rows.map((r, i) => `${x(i).toFixed(1)},${y(Number(r.net_revenue_usd||0)).toFixed(1)}`).join(' ');
  const maPts = rows.map((r, i) => `${x(i).toFixed(1)},${y(Number(r.revenue_7d_ma_usd||0)).toFixed(1)}`).join(' ');
  const areaPts = `${P},${H-P} ${revPts} ${x(rows.length-1).toFixed(1)},${H-P}`;

  const labelIdx = [0, Math.floor(rows.length/2), rows.length-1];
  const xLabels = labelIdx.map(i => `<text x="${x(i)}" y="${H-14}" text-anchor="middle" fill="#8ea0c7" font-size="11">${rows[i].metric_date}</text>`).join('');

  svg.innerHTML = `
    <defs>
      <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.32"/>
        <stop offset="100%" stop-color="#38bdf8" stop-opacity="0.0"/>
      </linearGradient>
    </defs>
    ${grid}
    <polygon points="${areaPts}" fill="url(#areaGrad)" />
    <polyline fill="none" stroke="#38bdf8" stroke-width="2" points="${revPts}" />
    <polyline fill="none" stroke="#818cf8" stroke-width="2.8" points="${maPts}" />
    ${xLabels}
  `;
}

(function init() {
  const s = DATA.summary || {};
  const dq = DATA.dq_scorecard || {};
  const rec = dq.reconciliation || {};

  document.getElementById('headerBadges').innerHTML = `
    <span class="badge">Engine: ${(DATA.backend || 'sqlite').toUpperCase()}</span>
    <span class="badge ok">DQ Pass Rate: ${dq.overall_pass_rate_pct || 0}%</span>
    <span class="badge ok">Reconciliation: ${rec.status || 'PASS'}</span>
    <span class="badge">Updated: ${DATA.generated_at}</span>
  `;

  document.getElementById('kpiCards').innerHTML = [
    ['Total Net Revenue', fmtUSD(s.total_net_rev), `GMV: ${fmtUSD(s.total_gmv)}`],
    ['Gross Margin', fmtUSD(s.total_margin), `${s.total_net_rev ? ((s.total_margin/s.total_net_rev)*100).toFixed(1) : 0}% margin`],
    ['Total Orders', fmtNum(s.total_orders), `AOV: ${fmtUSD(s.overall_aov)}`],
    ['Refund Rate', `${s.refund_rate_pct || 0}%`, `Sessions: ${fmtNum(s.total_sessions)}`],
    ['Funnel Conversion', `${s.cvr_pct || 0}%`, 'Session &rarr; Purchase'],
  ].map(([l, v, sub]) => `<div class="card"><div class="kpi-label">${l}</div><div class="kpi-val">${v}</div><div class="kpi-sub">${sub}</div></div>`).join('');

  renderRevenueLine();
  renderBars('catBars', DATA.category_rev, 'category', 'net_revenue_usd', fmtUSD);
  renderBars('chanBars', DATA.channel_rev, 'channel', 'net_revenue_usd', fmtUSD, 'linear-gradient(90deg,#818cf8,#c084fc)');
  renderBars('countryBars', DATA.country_rev, 'country', 'net_revenue_usd', fmtUSD, 'linear-gradient(90deg,#34d399,#2dd4bf)');

  document.getElementById('prodTable').innerHTML = `
    <thead><tr><th>Product</th><th>Category</th><th>ABC</th><th class="num">Units</th><th class="num">Net Revenue</th><th class="num">Margin %</th><th class="num">Return %</th></tr></thead>
    <tbody>${(DATA.top_products||[]).map(p => `
      <tr>
        <td><b>${p.product_name}</b> <span style="color:var(--muted)">(${p.product_id})</span></td>
        <td>${p.category}</td>
        <td><span class="pill ${p.abc_class}">${p.abc_class}</span></td>
        <td class="num">${fmtNum(p.units_sold)}</td>
        <td class="num">${fmtUSD(p.net_revenue_usd)}</td>
        <td class="num">${p.margin_pct}%</td>
        <td class="num">${p.return_rate_pct}%</td>
      </tr>`).join('')}</tbody>
  `;

  const f = DATA.funnel || {};
  renderBars('funnelBars', [
    {stage: 'Sessions', cnt: f.sessions||0},
    {stage: 'Product View', cnt: f.product_views||0},
    {stage: 'Add to Cart', cnt: f.add_to_carts||0},
    {stage: 'Checkout Start', cnt: f.checkouts||0},
    {stage: 'Purchase', cnt: f.purchases||0},
  ], 'stage', 'cnt', fmtNum, 'linear-gradient(90deg,#0ea5e9,#34d399)');
  renderBars('churnBars', DATA.churn_dist, 'churn_risk_tier', 'total_ltv', fmtUSD, 'linear-gradient(90deg,#f59e0b,#ef4444)');
  renderBars('tierBars', DATA.scd_stats, 'loyalty_tier', 'active_customers', fmtNum);

  document.getElementById('scdSummary').innerHTML = `
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
      <div class="node-chip"><b>Total SCD2 Rows</b><br><span style="font-size:1.3rem;color:var(--accent)">${fmtNum(rec.scd2_total_rows||0)}</span></div>
      <div class="node-chip"><b>Unique Customers</b><br><span style="font-size:1.3rem;color:var(--green)">${fmtNum(rec.scd2_unique_customers||0)}</span></div>
      <div class="node-chip"><b>Customers w/ History</b><br><span style="font-size:1.3rem;color:var(--amber)">${fmtNum(rec.scd2_customers_with_history||0)}</span></div>
      <div class="node-chip"><b>Silver&harr;Gold Delta</b><br><span style="font-size:1.3rem;color:var(--green)">$${rec.delta_usd||0}</span></div>
    </div>
  `;

  // Cohort Heatmap
  const coh = DATA.cohort || [];
  const months = [...new Set(coh.map(c => c.cohort_month))].sort();
  const maxIdx = Math.max(0, ...coh.map(c => c.cohort_index));
  const cohMap = {};
  coh.forEach(c => { cohMap[c.cohort_month + '|' + c.cohort_index] = c; });
  let ch = `<thead><tr><th>Cohort</th><th class="num">Size</th>` +
    Array.from({length: maxIdx + 1}, (_, i) => `<th>M${i}</th>`).join('') + `</tr></thead><tbody>`;
  months.forEach(m => {
    const base = cohMap[m + '|0'];
    ch += `<tr><td><b>${m}</b></td><td class="num">${base ? base.cohort_size : 0}</td>`;
    for (let i = 0; i <= maxIdx; i++) {
      const cell = cohMap[m + '|' + i];
      if (!cell) { ch += `<td style="color:#475569">-</td>`; continue; }
      const alpha = Math.max(0.12, Math.min(0.88, cell.retention_pct / 100));
      ch += `<td style="background:rgba(56,189,248,${alpha.toFixed(2)});color:${cell.retention_pct>50?'#06111f':'#e8eefc'}">${cell.retention_pct}%</td>`;
    }
    ch += `</tr>`;
  });
  document.getElementById('cohortTable').innerHTML = ch + `</tbody>`;

  // Quality Tab
  document.getElementById('dqKpis').innerHTML = [
    ['Overall Pass Rate', `${dq.overall_pass_rate_pct||0}%`, 'Contract validation'],
    ['Rows Inspected', fmtNum(dq.total_rows_in||0), 'Across 7 feeds'],
    ['Rows Quarantined', fmtNum(dq.total_rows_quarantined||0), 'Routed to DLQ'],
    ['Reconciliation', rec.status || 'PASS', `Delta: $${rec.delta_usd||0} USD`],
  ].map(([l, v, sub]) => `<div class="card"><div class="kpi-label">${l}</div><div class="kpi-val">${v}</div><div class="kpi-sub">${sub}</div></div>`).join('');

  document.getElementById('dqTable').innerHTML = `
    <thead><tr><th>Dataset</th><th>Owner</th><th>Ver</th><th class="num">Rows In</th><th class="num">Valid</th><th class="num">Quarantined</th><th class="num">Duplicates</th><th class="num">Pass %</th><th>Status</th><th>Schema Drift</th></tr></thead>
    <tbody>${(dq.datasets||[]).map(d => `
      <tr>
        <td><b>${d.dataset}</b></td>
        <td style="color:var(--muted)">${d.owner}</td>
        <td>${d.contract_version}</td>
        <td class="num">${fmtNum(d.rows_in)}</td>
        <td class="num">${fmtNum(d.rows_valid)}</td>
        <td class="num">${fmtNum(d.rows_quarantined)}</td>
        <td class="num">${fmtNum(d.duplicates_detected)}</td>
        <td class="num">${d.pass_rate_pct}%</td>
        <td><span class="pill ${d.status}">${d.status}</span></td>
        <td style="color:var(--amber)">${(d.extra_columns_drift||[]).join(', ') || 'None'}</td>
      </tr>`).join('')}</tbody>
  `;

  const aggRules = {};
  (dq.datasets||[]).forEach(d => {
    Object.entries(d.rule_failures||{}).forEach(([k, v]) => { aggRules[k] = (aggRules[k]||0) + Number(v); });
  });
  renderBars('ruleBars',
    Object.entries(aggRules).map(([rule, count]) => ({rule, count})).sort((a,b)=>b.count-a.count),
    'rule', 'count', fmtNum, 'linear-gradient(90deg,#f87171,#fbbf24)'
  );

  // Lineage Tab
  const nodesByLayer = {landing: [], bronze: [], silver: [], gold: []};
  (DATA.lineage.nodes || []).forEach(n => {
    if (nodesByLayer[n.layer]) nodesByLayer[n.layer].push(n.label);
  });
  document.getElementById('lineageCols').innerHTML = ['landing', 'bronze', 'silver', 'gold'].map(layer => `
    <div class="layer-col">
      <h4>${layer.toUpperCase()} (${nodesByLayer[layer].length})</h4>
      ${nodesByLayer[layer].map(lbl => `<div class="node-chip">${lbl}</div>`).join('')}
    </div>
  `).join('');

  document.getElementById('colLineageTable').innerHTML = `
    <thead><tr><th>Target Column</th><th>Sources</th><th>Business Rule</th></tr></thead>
    <tbody>${(DATA.lineage.column_lineage||[]).map(c => `
      <tr><td><code>${c.target}</code></td><td style="color:var(--muted)">${c.sources}</td><td>${c.rule}</td></tr>`).join('')}</tbody>
  `;

  document.getElementById('opsTable').innerHTML = `
    <thead><tr><th>Run ID</th><th>Mode</th><th>Status</th><th class="num">Duration</th><th class="num">Rows In</th><th class="num">DLQ</th><th>Reconcil.</th></tr></thead>
    <tbody>${(DATA.ops_runs||[]).map(r => `
      <tr>
        <td><code>${String(r.run_id).slice(0,8)}</code></td>
        <td>${r.mode}</td>
        <td><span class="pill ${r.status==='SUCCESS'?'PASS':r.status}">${r.status}</span></td>
        <td class="num">${r.duration_ms} ms</td>
        <td class="num">${fmtNum(r.total_rows_in)}</td>
        <td class="num">${fmtNum(r.total_rows_quarantined)}</td>
        <td><span class="pill ${r.reconciliation_status}">${r.reconciliation_status}</span></td>
      </tr>`).join('')}</tbody>
  `;

  document.getElementById('footerRight').textContent = `Lineage: ${DATA.lineage.node_count||0} nodes, ${DATA.lineage.edge_count||0} edges`;
})();
</script>
</body>
</html>
"""
