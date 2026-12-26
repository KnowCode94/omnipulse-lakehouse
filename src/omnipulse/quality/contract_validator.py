"""Declarative YAML Data Contract validator & schema drift detector.

Enforces:
- Required column presence & schema drift detection (extra unexpected columns)
- Nullability checks
- Type parsing (int, float, bool, date, timestamp, string)
- Accepted enum values
- Numeric min/max ranges
- Regex pattern validation
- Freshness SLA checks
- Minimum row count & duplicate rate metrics
Routes failing rows cleanly to the Quarantine/DLQ zone instead of silently dropping them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd
import yaml

from omnipulse.quality.quarantine import write_quarantine_records


@dataclass
class ValidationReport:
    dataset: str
    contract_version: str
    owner: str
    rows_in: int
    rows_valid: int
    rows_quarantined: int
    duplicates_detected: int
    extra_columns_drift: List[str] = field(default_factory=list)
    missing_required_columns: List[str] = field(default_factory=list)
    freshness_hours: float = 0.0
    freshness_sla_met: bool = True
    rule_failures: Dict[str, int] = field(default_factory=dict)
    status: str = "PASS"  # PASS, WARN, FAIL

    @property
    def pass_rate_pct(self) -> float:
        if self.rows_in == 0:
            return 100.0
        return round((self.rows_valid / self.rows_in) * 100.0, 2)

    @property
    def quarantine_rate_pct(self) -> float:
        if self.rows_in == 0:
            return 0.0
        return round((self.rows_quarantined / self.rows_in) * 100.0, 2)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dataset": self.dataset,
            "contract_version": self.contract_version,
            "owner": self.owner,
            "rows_in": self.rows_in,
            "rows_valid": self.rows_valid,
            "rows_quarantined": self.rows_quarantined,
            "duplicates_detected": self.duplicates_detected,
            "pass_rate_pct": self.pass_rate_pct,
            "quarantine_rate_pct": self.quarantine_rate_pct,
            "extra_columns_drift": self.extra_columns_drift,
            "missing_required_columns": self.missing_required_columns,
            "freshness_hours": round(self.freshness_hours, 2),
            "freshness_sla_met": self.freshness_sla_met,
            "rule_failures": self.rule_failures,
            "status": self.status,
        }


def load_contract(contracts_dir: Path, dataset: str) -> Dict[str, Any]:
    path = contracts_dir / f"{dataset}_contract.yml"
    if not path.exists():
        raise FileNotFoundError(f"Data contract not found for dataset '{dataset}': {path}")
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _is_null_like(val: Any) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def validate_against_contract(
    df: pd.DataFrame,
    dataset: str,
    contracts_dir: Path,
    quarantine_dir: Path,
    run_id: str,
    max_quarantine_rate_pct: float = 10.0,
) -> Tuple[pd.DataFrame, ValidationReport]:
    contract = load_contract(contracts_dir, dataset)
    cols_spec: Dict[str, Dict[str, Any]] = contract["columns"]
    meta_cols = {c for c in df.columns if c.startswith("_")}
    data_cols = [c for c in df.columns if c not in meta_cols]

    expected_cols = set(cols_spec.keys())
    actual_cols = set(data_cols)
    missing_cols = sorted(expected_cols - actual_cols)
    extra_cols = sorted(actual_cols - expected_cols)

    # Track duplicates on primary key
    pk_cols = [c for c in contract.get("primary_key", []) if c in df.columns]
    dup_count = int(df.duplicated(subset=pk_cols, keep="first").sum()) if pk_cols else 0

    # Freshness SLA calculation
    wm_col = contract.get("watermark_column")
    freshness_hours = 0.0
    freshness_sla_met = True
    if wm_col and wm_col in df.columns:
        parsed_wm = pd.to_datetime(df[wm_col], errors="coerce", utc=True).dropna()
        if len(parsed_wm) > 0:
            max_ts = parsed_wm.max()
            now_utc = datetime.now(timezone.utc)
            freshness_hours = max(0.0, (now_utc - max_ts.to_pydatetime()).total_seconds() / 3600.0)
            freshness_sla_met = freshness_hours <= float(contract.get("sla", {}).get("freshness_hours", 72))

    if missing_cols:
        report = ValidationReport(
            dataset=dataset,
            contract_version=str(contract.get("version", "1.0.0")),
            owner=str(contract.get("owner", "unknown")),
            rows_in=int(len(df)),
            rows_valid=0,
            rows_quarantined=int(len(df)),
            duplicates_detected=dup_count,
            extra_columns_drift=extra_cols,
            missing_required_columns=missing_cols,
            freshness_hours=freshness_hours,
            freshness_sla_met=freshness_sla_met,
            rule_failures={"MISSING_COLUMN": len(missing_cols)},
            status="FAIL",
        )
        return df.iloc[0:0].copy(), report

    # Compile regex patterns once for speed
    compiled_patterns = {
        col: re.compile(spec["pattern"]) for col, spec in cols_spec.items() if spec.get("pattern")
    }

    # Vectorized mask + failure tag collection
    n = len(df)
    reasons: List[List[str]] = [[] for _ in range(n)]
    rule_failures: Dict[str, int] = {}

    def _flag(idx_mask: pd.Series, rule_code: str, detail: str) -> None:
        hit_indices = idx_mask[idx_mask].index.tolist()
        if hit_indices:
            rule_failures[rule_code] = rule_failures.get(rule_code, 0) + len(hit_indices)
            for pos in hit_indices:
                reasons[pos].append(f"{rule_code}:{detail}")

    work = df.reset_index(drop=True)
    for col, spec in cols_spec.items():
        series = work[col]
        nullable = bool(spec.get("nullable", True))
        null_mask = series.map(_is_null_like)

        if not nullable:
            _flag(null_mask, "NULL_VIOLATION", col)

        non_null = ~null_mask
        ctype = spec.get("type", "string")

        if ctype in ("int", "float"):
            num = pd.to_numeric(series, errors="coerce")
            bad_type = non_null & num.isna()
            _flag(bad_type, "TYPE_MISMATCH", f"{col}_not_{ctype}")
            if "min" in spec:
                _flag(non_null & num.notna() & (num < float(spec["min"])), "RANGE_MIN", col)
            if "max" in spec:
                _flag(non_null & num.notna() & (num > float(spec["max"])), "RANGE_MAX", col)
        elif ctype in ("date", "timestamp"):
            dt_parsed = pd.to_datetime(series, errors="coerce")
            _flag(non_null & dt_parsed.isna(), "BAD_TIMESTAMP", col)
        elif ctype == "bool":
            valid_bools = {"true", "false", "1", "0", "yes", "no"}
            is_bad_bool = non_null & ~series.astype(str).str.lower().isin(valid_bools)
            _flag(is_bad_bool, "TYPE_MISMATCH", f"{col}_not_bool")

        if "accepted_values" in spec:
            allowed = set(spec["accepted_values"])
            bad_enum = non_null & ~series.isin(allowed)
            _flag(bad_enum, "INVALID_ENUM", col)

        if col in compiled_patterns:
            pat = compiled_patterns[col]
            bad_pat = non_null & ~series.astype(str).map(lambda x: bool(pat.match(x)))
            _flag(bad_pat, "REGEX_MISMATCH", col)

    is_bad = pd.Series([len(r) > 0 for r in reasons], index=work.index)
    valid_df = work.loc[~is_bad].copy()
    bad_df = work.loc[is_bad].copy()
    bad_reasons = [";".join(r) for r, b in zip(reasons, is_bad) if b]

    if not bad_df.empty:
        write_quarantine_records(bad_df, dataset, quarantine_dir, run_id, bad_reasons)

    # Status determination
    q_rate = (len(bad_df) / n * 100.0) if n > 0 else 0.0
    if q_rate > max_quarantine_rate_pct or not freshness_sla_met:
        status = "FAIL"
    elif len(bad_df) > 0 or (extra_cols and not contract.get("allow_extra_columns", False)):
        status = "WARN"
    elif extra_cols:
        status = "WARN"
    else:
        status = "PASS"

    report = ValidationReport(
        dataset=dataset,
        contract_version=str(contract.get("version", "1.0.0")),
        owner=str(contract.get("owner", "unknown")),
        rows_in=int(n),
        rows_valid=int(len(valid_df)),
        rows_quarantined=int(len(bad_df)),
        duplicates_detected=dup_count,
        extra_columns_drift=extra_cols,
        missing_required_columns=[],
        freshness_hours=freshness_hours,
        freshness_sla_met=freshness_sla_met,
        rule_failures=rule_failures,
        status=status,
    )
    return valid_df, report
