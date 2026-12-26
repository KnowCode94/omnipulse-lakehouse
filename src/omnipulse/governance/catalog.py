"""Auto-generated living Data Catalog Markdown built from YAML contracts & live warehouse schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

import yaml

from omnipulse.warehouse import SQLWarehouse


def generate_data_catalog(contracts_dir: Path, governance_dir: Path, warehouse: SQLWarehouse) -> Path:
    governance_dir.mkdir(parents=True, exist_ok=True)
    out_path = governance_dir / "data_catalog.md"

    lines = [
        "# OmniPulse Lakehouse — Living Data Catalog",
        "",
        f"> Auto-generated on `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}` | Warehouse Backend: `{warehouse.backend}`",
        "",
        "## 1. Source Data Contracts & PII Inventory",
        "",
        "| Dataset | Owner | Domain | Version | Primary Key | Freshness SLA (h) | PII Columns |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    pii_rows = []
    for cfile in sorted(contracts_dir.glob("*_contract.yml")):
        contract = yaml.safe_load(cfile.read_text(encoding="utf-8"))
        pii_cols = [col for col, spec in contract["columns"].items() if spec.get("pii")]
        lines.append(
            f"| `{contract['dataset']}` | {contract['owner']} | {contract['domain']} | "
            f"{contract['version']} | `{', '.join(contract['primary_key'])}` | "
            f"{contract['sla']['freshness_hours']} | {', '.join(f'`{c}`' for c in pii_cols) or 'None'} |"
        )
        for col in pii_cols:
            spec = contract["columns"][col]
            pii_rows.append((contract["dataset"], col, spec.get("classification", "PII"), "SHA-256 salted hash / masked in Silver+"))

    lines.extend(
        [
            "",
            "## 2. PII Classification & Protection Controls",
            "",
            "| Dataset | Column | Classification | Protection Control |",
            "| :--- | :--- | :--- | :--- |",
        ]
    )
    for ds, col, cls, ctrl in pii_rows:
        lines.append(f"| `{ds}` | `{col}` | **{cls}** | {ctrl} |")

    lines.extend(
        [
            "",
            "## 3. Warehouse Table Inventory (Live Row Counts)",
            "",
            "| Table / View | Row Count | Layer |",
            "| :--- | ---: | :--- |",
        ]
    )
    row_counts: Dict[str, int] = {}
    for tbl in warehouse.list_tables():
        try:
            df = warehouse.query_df(f"SELECT COUNT(*) AS cnt FROM {tbl}")
            cnt = int(df["cnt"].iloc[0])
        except Exception:
            cnt = -1
        row_counts[tbl] = cnt
        layer = tbl.split("_")[0].upper() if "_" in tbl else "OTHER"
        lines.append(f"| `{tbl}` | {cnt:,} | {layer} |")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
