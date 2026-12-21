"""Флэттенинг eval-сводки в MLflow params/metrics (METRICS-0.4).

Читает отчёт promptfoo (и опционально базовый отчёт для PSI/регрессии),
собирает params (model, prompt_version, commit_sha) и metrics (pass_rate,
f1_per_role = f1_<role>, pr_auc, psi, regression_rate, mde). Логирование — через
scripts/mlflow_tracker.py (soft-degradation: без MLflow/при выключенном флаге
метрики только возвращаются, ничего не пишется).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from mlflow_tracker import track_run  # noqa: E402

from idea_to_spec.metrics import minimum_detectable_effect, required_sample_size  # noqa: E402
from summarize_eval import compare_reports, role_item_metrics, summarize  # noqa: E402

#: Дефолтный эффект для оценки требуемого размера выборки.
DEFAULT_MDE = 0.05


def build_params(*, model: str, prompt_version: str, commit_sha: str) -> dict[str, str]:
    """Собрать MLflow-параметры прогона.

    Args:
        model: Имя модели/тег прогона.
        prompt_version: Версия промптов.
        commit_sha: SHA коммита.

    Returns:
        Параметры {model, prompt_version, commit_sha}.
    """
    return {"model": model, "prompt_version": prompt_version, "commit_sha": commit_sha}


def build_metrics(
    report_path: Path,
    *,
    baseline_path: Path | None = None,
    mde: float = DEFAULT_MDE,
) -> dict[str, float]:
    """Собрать MLflow-метрики из отчёта eval.

    Args:
        report_path: Отчёт promptfoo текущей версии.
        baseline_path: Отчёт базовой версии (для psi/regression_rate).
        mde: Эффект для расчёта требуемого размера выборки.

    Returns:
        Плоский словарь метрик: pass_rate, f1, precision, recall, pr_auc,
        f1_<role>, mde, sample_size_required, psi/regression_rate (если baseline).
    """
    summary = summarize(report_path)
    metrics: dict[str, float] = {
        "pass_rate": float(summary["pass_rate"]),
        "f1": float(summary["f1"]),
        "precision": float(summary["precision"]),
        "recall": float(summary["recall"]),
        "pr_auc": float(summary["pr_auc"]),
    }
    for role, role_stats in role_item_metrics(report_path).items():
        metrics[f"f1_{role}"] = float(role_stats["f1"])
    total = int(summary["total"])
    pass_rate = float(summary["pass_rate"])
    if total > 0 and 0.0 < pass_rate < 1.0:
        metrics["mde"] = round(minimum_detectable_effect(pass_rate, total), 4)
        if pass_rate + mde <= 1.0:
            metrics["sample_size_required"] = float(required_sample_size(pass_rate, mde))
    else:
        metrics["mde"] = 0.0
    if baseline_path is not None:
        comparison = compare_reports(baseline_path, report_path)
        metrics["psi"] = float(comparison["psi"])
        metrics["regression_rate"] = float(comparison["regression"]["roll_rate"])
    return metrics


def log_eval(
    report_path: Path,
    *,
    model: str,
    prompt_version: str,
    commit_sha: str,
    baseline_path: Path | None = None,
    mde: float = DEFAULT_MDE,
) -> dict[str, Any]:
    """Залогировать params и metrics в MLflow (soft-degradation).

    Args:
        report_path: Отчёт promptfoo.
        model: Имя модели/тег.
        prompt_version: Версия промптов.
        commit_sha: SHA коммита.
        baseline_path: Базовый отчёт для psi/regression_rate.
        mde: Эффект для sample size.

    Returns:
        Словарь {"params", "metrics"} (даже если MLflow выключен).
    """
    params = build_params(model=model, prompt_version=prompt_version, commit_sha=commit_sha)
    metrics = build_metrics(report_path, baseline_path=baseline_path, mde=mde)
    with track_run("eval-metrics", params=params) as recorder:
        recorder.log_metrics(metrics)
    return {"params": params, "metrics": metrics}


def main(argv: list[str] | None = None) -> int:
    """CLI: залогировать метрики отчёта в MLflow.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — метрики собраны и залогированы (или soft-degraded).
    """
    parser = argparse.ArgumentParser(description="Залогировать метрики eval в MLflow")
    parser.add_argument("report", type=Path, help="JSON-отчёт promptfoo")
    parser.add_argument("--model", default="unknown")
    parser.add_argument("--prompt-version", default="current")
    parser.add_argument("--commit", default="unknown")
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--mde", type=float, default=DEFAULT_MDE)
    args = parser.parse_args(argv)
    result = log_eval(
        args.report,
        model=args.model,
        prompt_version=args.prompt_version,
        commit_sha=args.commit,
        baseline_path=args.baseline,
        mde=args.mde,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
