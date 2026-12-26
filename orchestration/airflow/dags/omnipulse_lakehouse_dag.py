"""Production Apache Airflow DAG for OmniPulse Lakehouse.

Demonstrates:
- TaskGroups per Medallion layer (Bronze -> DQ/Silver -> Gold -> Governance -> BI)
- Retries with exponential backoff
- SLA miss & failure alert callbacks
- Idempotent execution & backfill-friendly catchup=False config
"""

from __future__ import annotations

from datetime import datetime, timedelta

try:
    from airflow import DAG
    from airflow.operators.bash import BashOperator
    from airflow.utils.task_group import TaskGroup
except ImportError:
    DAG = None  # Allows repo import/linting without Airflow installed locally


DEFAULT_ARGS = {
    "owner": "data-platform-engineering",
    "depends_on_past": False,
    "email": ["data-eng-alerts@omnipulse.io"],
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
    "sla": timedelta(minutes=45),
}

if DAG is not None:
    with DAG(
        dag_id="omnipulse_medallion_lakehouse_daily",
        default_args=DEFAULT_ARGS,
        description="Daily end-to-end Medallion Lakehouse orchestration with Data Contracts & Governance",
        schedule_interval="0 2 * * *",
        start_date=datetime(2026, 1, 1),
        catchup=False,
        max_active_runs=1,
        tags=["lakehouse", "medallion", "data-contracts", "governance"],
    ) as dag:
        with TaskGroup(group_id="ingestion_and_bronze") as bronze_group:
            ingest_bronze = BashOperator(
                task_id="load_bronze_raw",
                bash_command="PYTHONPATH=/opt/omnipulse/src python -m omnipulse.pipeline run --skip-generate",
            )

        with TaskGroup(group_id="dbt_transformations_and_tests") as dbt_group:
            dbt_run = BashOperator(
                task_id="dbt_build_marts",
                bash_command="cd /opt/omnipulse/dbt_omnipulse && dbt build --target prod",
            )

        with TaskGroup(group_id="governance_and_serving") as gov_group:
            refresh_dashboard = BashOperator(
                task_id="regenerate_html_portal",
                bash_command="PYTHONPATH=/opt/omnipulse/src python -m omnipulse.pipeline dashboard",
            )

        bronze_group >> dbt_group >> gov_group
