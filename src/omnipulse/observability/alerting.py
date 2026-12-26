"""Alerting payload builder (Slack Block Kit / PagerDuty-ready JSON written locally for safe testing)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def build_slack_alert_payload(
    channel: str,
    run_id: str,
    severity: str,
    title: str,
    details: Dict[str, Any],
    anomalies: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    emoji = {"INFO": ":white_check_mark:", "WARN": ":warning:", "CRITICAL": ":rotating_light:"}.get(severity, ":bell:")
    fields = [{"type": "mrkdwn", "text": f"*{k}:*\n`{v}`"} for k, v in details.items()]
    blocks: List[Dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": f"{emoji} OmniPulse Lakehouse — {title}"}},
        {"type": "section", "fields": fields[:10]},
    ]
    if anomalies:
        lines = "\n".join(
            f"• {a['metric_date']}: {a['orders_count']} orders (z={a['z_score']})" for a in anomalies[:5]
        )
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Volume Anomalies:*\n{lines}"}})
    return {
        "channel": channel,
        "severity": severity,
        "run_id": run_id,
        "emitted_at": datetime.now(timezone.utc).isoformat(),
        "blocks": blocks,
    }


def emit_alert(logs_dir: Path, payload: Dict[str, Any]) -> Path:
    logs_dir.mkdir(parents=True, exist_ok=True)
    alert_file = logs_dir / "alerts.jsonl"
    with open(alert_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, default=str) + "\n")
    return alert_file
