"""End-to-end checks verifying generated governance, lineage, catalog & interactive HTML portal."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from omnipulse.config import PipelineConfig


def test_e2e_artifacts_generated(test_cfg: PipelineConfig, first_run_result: Dict[str, Any]) -> None:
    assert first_run_result["status"] in ("SUCCESS", "WARN")
    assert first_run_result["scorecard"]["total_rows_quarantined"] > 0
    assert Path(first_run_result["dashboard_path"]).exists()
    assert Path(first_run_result["catalog_path"]).exists()
    assert (test_cfg.governance_dir / "lineage.json").exists()
    assert (test_cfg.governance_dir / "lineage.mmd").exists()
    assert (test_cfg.reports_dir / "dq_scorecard.json").exists()
    assert (test_cfg.logs_dir / "alerts.jsonl").exists()

    html = Path(first_run_result["dashboard_path"]).read_text(encoding="utf-8")
    assert "OmniPulse Lakehouse" in html
    assert "__DATA_PAYLOAD__" not in html
