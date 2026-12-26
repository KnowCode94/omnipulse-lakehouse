"""Shared pytest fixtures spinning up an isolated mini OmniPulse Lakehouse in tmp_path."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import pytest

from omnipulse.config import PipelineConfig, load_config
from omnipulse.pipeline import run_full_pipeline


@pytest.fixture(scope="session")
def test_workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("omnipulse_e2e")


@pytest.fixture(scope="session")
def test_cfg(test_workspace: Path) -> PipelineConfig:
    cfg = load_config(base_dir_override=test_workspace)
    # Fast, realistic mini-scale parameters for automated CI tests
    cfg.generator.update(
        {
            "seed": 123,
            "n_customers": 120,
            "n_products": 25,
            "n_orders": 450,
            "n_clickstream_events": 1500,
            "history_days": 90,
            "dirty_rate": 0.03,
            "duplicate_rate": 0.03,
            "late_arrival_rate": 0.05,
        }
    )
    return cfg


@pytest.fixture(scope="session")
def first_run_result(test_cfg: PipelineConfig) -> Dict[str, Any]:
    return run_full_pipeline(test_cfg, skip_generate=False, mode="full")
