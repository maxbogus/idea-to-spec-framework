"""DAG оценки метрик eval (METRICS-0.5).

Оркестрирует eval-слой фреймворка: детерминированный mock-replay и реальный
прогон на Ollama (если доступен), сводку (summarize_eval.py), гейты
(check_gate.py) и логирование в MLflow (eval_to_mlflow.py).

Паттерн из thefeelingsdiary/dags/bench_dag.py: ShortCircuit-гейты пропускают
ветку без нужного условия; прогон идемпотентен (перезапись eval-results/*.json);
MLflow — observability, не источник истины (soft-degradation).
"""
from __future__ import annotations

import os
import shutil
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator, ShortCircuitOperator

REPO = Path("/opt/itsf")
SCRIPTS = REPO / "scripts"
RESULTS = Path(os.environ.get("ITSF_EVAL_RESULTS", REPO / "eval-results"))
PROMPTFOO = str(REPO / "node_modules" / ".bin" / "promptfoo")
SCHEDULE = os.environ.get("ITSF_METRICS_SCHEDULE", "@once")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
EVAL_MODEL = os.environ.get("ITSF_EVAL_MODEL", "qwen3:8b")
PROMPT_VERSION = os.environ.get("ITSF_PROMPT_VERSION", "current")
COMMIT_SHA = os.environ.get("ITSF_COMMIT_SHA", "unknown")

MLFLOW_ENV = {
    "MLFLOW_TRACKING_URI": os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000"),
    "ITSF_MLFLOW": os.environ.get("ITSF_MLFLOW", "1"),
}

DEFAULT_ARGS = {
    "owner": "itsf",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=1),
    "execution_timeout": timedelta(hours=1),
    "email_on_failure": False,
}

MOCK_REPORT = RESULTS / "eval-mock.json"
REAL_REPORT = RESULTS / "eval-real.json"


def _has_promptfoo() -> bool:
    """Есть ли node и promptfoo (иначе eval-ветка пропускается)."""
    return shutil.which("node") is not None and Path(PROMPTFOO).is_file()


def _has_ollama() -> bool:
    """Доступен ли Ollama для реального прогона."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=3) as response:
            return response.status == 200
    except Exception:
        return False


def _mock_command() -> str:
    """Детерминированный replay без LLM → MOCK_REPORT."""
    return (
        f"mkdir -p {RESULTS} && "
        f"python {SCRIPTS / 'make_eval_config.py'} "
        f"--template {REPO / 'eval' / 'promptfooconfig.mock.yaml'} "
        f"--out {REPO / '.eval-config-mock.yaml'} && "
        f"{PROMPTFOO} eval -c {REPO / '.eval-config-mock.yaml'} "
        f"--no-cache --no-progress-bar -o {MOCK_REPORT} && "
        f"rm -f {REPO / '.eval-config-mock.yaml'}"
    )


def _real_command() -> str:
    """Реальный прогон на Ollama → REAL_REPORT."""
    return (
        f"mkdir -p {RESULTS} && "
        f"python {SCRIPTS / 'make_eval_config.py'} --model {EVAL_MODEL} "
        f"--out {REPO / '.eval-config.yaml'} && "
        f"{PROMPTFOO} eval -c {REPO / '.eval-config.yaml'} "
        f"--no-cache --no-progress-bar -o {REAL_REPORT} && "
        f"rm -f {REPO / '.eval-config.yaml'}"
    )


def _summarize_command(report: Path) -> str:
    """Сводка метрик (`--json`) рядом с отчётом."""
    return (
        f"python {SCRIPTS / 'summarize_eval.py'} {report} --json "
        f"> {report.with_suffix('.summary.json')}"
    )


def _log_command(report: Path) -> str:
    """Логирование метрик в MLflow (soft-degradation через `|| true`)."""
    return (
        f"python {SCRIPTS / 'eval_to_mlflow.py'} {report} --model {EVAL_MODEL} "
        f"--prompt-version {PROMPT_VERSION} --commit {COMMIT_SHA} || true"
    )


def _gate_check() -> dict[str, int]:
    """check_gate по эталонным прогонам output/auto-* (report-only)."""
    import check_gate

    runs = sorted((REPO / "output").glob("auto-*"))
    checked = 0
    failed = 0
    for run in runs:
        report = run / "validation-report.md"
        if not report.is_file():
            continue
        checked += 1
        if check_gate.check_file(report):
            failed += 1
    return {"runs": checked, "failed": failed}


with DAG(
    dag_id="metrics_dag",
    description="Оценка метрик eval: mock/real прогоны, сводка, гейты, MLflow",
    default_args=DEFAULT_ARGS,
    schedule=SCHEDULE,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["itsf", "eval", "metrics", "mlflow"],
) as dag:
    should_eval = ShortCircuitOperator(task_id="should_eval", python_callable=_has_promptfoo)

    eval_mock = BashOperator(
        task_id="eval_mock", bash_command=_mock_command(), cwd=str(REPO), env=MLFLOW_ENV
    )
    summarize_mock = BashOperator(
        task_id="summarize_mock", bash_command=_summarize_command(MOCK_REPORT), cwd=str(REPO)
    )
    log_mock = BashOperator(
        task_id="log_mock", bash_command=_log_command(MOCK_REPORT), cwd=str(REPO), env=MLFLOW_ENV
    )

    should_ollama = ShortCircuitOperator(task_id="should_ollama", python_callable=_has_ollama)

    eval_real = BashOperator(
        task_id="eval_real", bash_command=_real_command(), cwd=str(REPO), env=MLFLOW_ENV
    )
    summarize_real = BashOperator(
        task_id="summarize_real", bash_command=_summarize_command(REAL_REPORT), cwd=str(REPO)
    )
    log_real = BashOperator(
        task_id="log_real", bash_command=_log_command(REAL_REPORT), cwd=str(REPO), env=MLFLOW_ENV
    )

    gates = PythonOperator(task_id="gates", python_callable=_gate_check)

    should_eval >> eval_mock >> summarize_mock >> log_mock
    should_eval >> should_ollama >> eval_real >> summarize_real >> log_real
    should_eval >> gates
