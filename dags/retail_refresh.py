from datetime import datetime, timedelta, timezone
import os

from airflow import DAG
from airflow.operators.bash import BashOperator


with DAG(
    dag_id="retail_refresh",
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
):
    BashOperator(
        task_id="refresh_warehouse",
        bash_command=(
            'args=("$RETAIL_INPUT" --encoding "$RETAIL_ENCODING"); '
            'if [[ -n "$RETAIL_DATE_FORMAT" ]]; then args+=(--date-format "$RETAIL_DATE_FORMAT"); fi; '
            'python /opt/retail/pipeline.py "${args[@]}"'
        ),
        env={
            "RETAIL_INPUT": os.getenv("RETAIL_INPUT", "/opt/retail/data/sample.csv"),
            "RETAIL_DATE_FORMAT": os.getenv("RETAIL_DATE_FORMAT", ""),
            "RETAIL_ENCODING": os.getenv("RETAIL_ENCODING", "utf-8-sig"),
        },
        append_env=True,
    )
