"""Typed configuration loader for OmniPulse Lakehouse."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict

import yaml


def _resolve_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class PipelineConfig:
    root_dir: Path
    project_name: str
    version: str
    environment: str
    owner: str
    slack_channel: str
    landing_dir: Path
    bronze_dir: Path
    silver_dir: Path
    gold_dir: Path
    quarantine_dir: Path
    manifest_dir: Path
    reports_dir: Path
    governance_dir: Path
    logs_dir: Path
    contracts_dir: Path
    preferred_format: str
    warehouse_backend: str
    sqlite_path: Path
    duckdb_path: Path
    pii_salt: str
    generator: Dict[str, Any] = field(default_factory=dict)
    sla: Dict[str, Any] = field(default_factory=dict)
    governance: Dict[str, Any] = field(default_factory=dict)

    def ensure_dirs(self) -> None:
        for d in (
            self.landing_dir,
            self.bronze_dir,
            self.silver_dir,
            self.gold_dir,
            self.quarantine_dir,
            self.manifest_dir,
            self.reports_dir,
            self.governance_dir,
            self.logs_dir,
            self.sqlite_path.parent,
            self.duckdb_path.parent,
        ):
            d.mkdir(parents=True, exist_ok=True)


def load_config(config_path: Path | None = None, base_dir_override: Path | None = None) -> PipelineConfig:
    root_dir = _resolve_project_root()
    cfg_path = config_path or (root_dir / "configs" / "pipeline_config.yml")
    with open(cfg_path, "r", encoding="utf-8") as fh:
        raw: Dict[str, Any] = yaml.safe_load(fh)

    base = base_dir_override or root_dir
    storage = raw["storage"]
    outputs = raw["outputs"]
    gov = raw["governance"]
    env_salt_name = gov.get("pii_salt_env_var", "OMNIPULSE_PII_SALT")
    pii_salt = os.environ.get(env_salt_name, gov.get("default_dev_salt", "dev-salt"))

    if base_dir_override is not None:
        data_root = base_dir_override / "data"
        sqlite_path = base_dir_override / "warehouse" / "omnipulse.db"
        duckdb_path = base_dir_override / "warehouse" / "omnipulse.duckdb"
        reports_dir = base_dir_override / "reports"
        governance_dir = base_dir_override / "governance"
        logs_dir = base_dir_override / "logs"
    else:
        data_root = base / storage["base_dir"]
        sqlite_path = base / storage["sqlite_path"]
        duckdb_path = base / storage["duckdb_path"]
        reports_dir = base / outputs["reports_dir"]
        governance_dir = base / outputs["governance_dir"]
        logs_dir = base / outputs["logs_dir"]

    cfg = PipelineConfig(
        root_dir=root_dir,
        project_name=raw["project"]["name"],
        version=raw["project"]["version"],
        environment=raw["project"]["environment"],
        owner=raw["project"]["owner"],
        slack_channel=raw["project"]["slack_channel"],
        landing_dir=data_root / "landing",
        bronze_dir=data_root / "bronze",
        silver_dir=data_root / "silver",
        gold_dir=data_root / "gold",
        quarantine_dir=data_root / "quarantine",
        manifest_dir=data_root / "_manifest",
        reports_dir=reports_dir,
        governance_dir=governance_dir,
        logs_dir=logs_dir,
        contracts_dir=root_dir / raw["contracts_dir"],
        preferred_format=storage.get("preferred_format", "auto"),
        warehouse_backend=storage.get("warehouse_backend", "auto"),
        sqlite_path=sqlite_path,
        duckdb_path=duckdb_path,
        pii_salt=pii_salt,
        generator=raw.get("generator", {}),
        sla=raw.get("sla", {}),
        governance=gov,
    )
    cfg.ensure_dirs()
    return cfg
