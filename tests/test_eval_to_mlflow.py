"""Проверки флэттенинга eval-сводки в MLflow-метрики (METRICS-0.4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from eval_to_mlflow import build_metrics, build_params, log_eval


def _synth(
    case_id: str,
    role: str,
    output: str,
    success: bool,
    *,
    must_contain: list[str] | None = None,
    must_not_contain: list[str] | None = None,
) -> dict[str, Any]:
    """Собрать результат отчёта с ролью и контрактом."""
    contract = {
        "id": case_id,
        "scenario": role.upper(),
        "must_contain": must_contain or [],
        "must_not_contain": must_not_contain or [],
    }
    return {
        "vars": {
            "id": case_id,
            "role": role,
            "scenario": role.upper(),
            "contract": json.dumps(contract, ensure_ascii=False),
        },
        "response": {"output": output},
        "success": success,
    }


def _write(tmp_path: Path, name: str, results: list[dict[str, Any]]) -> Path:
    """Записать отчёт promptfoo во временный файл."""
    report = tmp_path / name
    report.write_text(
        json.dumps({"results": {"results": results}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return report


def test_build_params() -> None:
    """params = {model, prompt_version, commit_sha}."""
    params = build_params(model="qwen3:8b", prompt_version="v1", commit_sha="abc123")
    assert params == {"model": "qwen3:8b", "prompt_version": "v1", "commit_sha": "abc123"}


def test_build_metrics_includes_per_role_and_mde(tmp_path: Path) -> None:
    """metrics содержат pass_rate/pr_auc/f1_<role>/mde."""
    report = _write(
        tmp_path,
        "eval.json",
        [
            _synth("C1", "business-analyst", "A B", True, must_contain=["A", "B"]),
            _synth("C2", "system-analyst", "A", False, must_contain=["A", "B"]),
        ],
    )
    metrics = build_metrics(report)
    assert "pass_rate" in metrics
    assert "pr_auc" in metrics
    assert "mde" in metrics
    assert metrics["f1_business-analyst"] == pytest.approx(1.0)
    assert "f1_system-analyst" in metrics


def test_build_metrics_with_baseline_adds_psi_and_regression(tmp_path: Path) -> None:
    """С базовым отчётом добавляются psi и regression_rate."""
    base_dir = tmp_path / "base"
    cur_dir = tmp_path / "cur"
    base_dir.mkdir()
    cur_dir.mkdir()
    baseline = _write(
        base_dir,
        "eval.json",
        [
            _synth("C1", "ba", "A B", True, must_contain=["A", "B"]),
            _synth("C2", "ba", "A B", True, must_contain=["A", "B"]),
        ],
    )
    current = _write(
        cur_dir,
        "eval.json",
        [
            _synth("C1", "ba", "A B", True, must_contain=["A", "B"]),
            _synth("C2", "ba", "", False, must_contain=["A", "B"]),
        ],
    )
    metrics = build_metrics(current, baseline_path=baseline)
    assert metrics["psi"] >= 0.0
    assert metrics["regression_rate"] == pytest.approx(0.5)


def test_log_eval_disabled_returns_metrics(monkeypatch: Any, tmp_path: Path) -> None:
    """При ITSF_MLFLOW=0 лог — no-op, но params/metrics возвращаются."""
    monkeypatch.setenv("ITSF_MLFLOW", "0")
    report = _write(tmp_path, "eval.json", [_synth("C1", "ba", "A", True, must_contain=["A"])])
    result = log_eval(report, model="qwen3:8b", prompt_version="v1", commit_sha="abc")
    assert result["params"]["model"] == "qwen3:8b"
    assert result["metrics"]["pass_rate"] == 1.0
