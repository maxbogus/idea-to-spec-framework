"""Проверки MLflow-трекера с soft-degradation (METRICS-0.3).

Трекинг — observability, не источник истины: без MLflow или при выключенном
флаге всё становится no-op и не роняет eval. Тесты идут без установленного
mlflow — через фейковый модуль.
"""

from __future__ import annotations

from typing import Any

import pytest
from mlflow_tracker import (
    ENV_FLAG,
    EXPERIMENT,
    MlflowRecorder,
    NullRecorder,
    track_run,
    tracking_enabled,
)


class _FakeMlflow:
    """Фейковый mlflow: пишет вызовы в поля."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.experiment: str | None = None
        self.params: dict[str, str] | None = None
        self.metrics: dict[str, float] = {}
        self.started = False
        self.ended = False

    def set_experiment(self, name: str) -> None:
        self.experiment = name
        self.calls.append("set_experiment")

    def start_run(self, run_name: str | None = None) -> None:
        self.started = True
        self.calls.append(f"start_run:{run_name}")

    def end_run(self) -> None:
        self.ended = True
        self.calls.append("end_run")

    def log_params(self, params: dict[str, str]) -> None:
        self.params = dict(params)
        self.calls.append("log_params")

    def log_metrics(self, metrics: dict[str, float]) -> None:
        self.metrics.update(metrics)
        self.calls.append("log_metrics")


class _FailingMlflow(_FakeMlflow):
    """mlflow, у которого запись падает: трекер обязан это проглотить."""

    def log_params(self, params: dict[str, str]) -> None:
        raise RuntimeError("boom params")

    def log_metrics(self, metrics: dict[str, float]) -> None:
        raise RuntimeError("boom metrics")


def test_disabled_by_default(monkeypatch: Any) -> None:
    """Без env трекинг выключен — локальную БД не пишем неожиданно."""
    monkeypatch.delenv(ENV_FLAG, raising=False)
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    assert tracking_enabled() is False
    fake = _FakeMlflow()
    with track_run("off", {"a": 1}, mlflow_module=fake) as recorder:
        assert isinstance(recorder, NullRecorder)
        recorder.log_metrics({"m": 1.0})
    assert fake.calls == []


def test_disabled_by_env_flag(monkeypatch: Any) -> None:
    """ITSF_MLFLOW=0 — принудительно no-op даже с фейковым mlflow."""
    monkeypatch.setenv(ENV_FLAG, "0")
    fake = _FakeMlflow()
    with track_run("off", mlflow_module=fake) as recorder:
        assert isinstance(recorder, NullRecorder)
    assert fake.calls == []


def test_enabled_logs_params_and_metrics(monkeypatch: Any) -> None:
    """Включено + фейковый mlflow: логируются params и metrics, run закрыт."""
    monkeypatch.setenv(ENV_FLAG, "1")
    fake = _FakeMlflow()
    with track_run("run", {"device": "cpu", "samples": 5}, mlflow_module=fake) as recorder:
        recorder.log_metrics({"pass_rate": 0.9})
    assert fake.experiment == EXPERIMENT
    assert fake.params == {"device": "cpu", "samples": "5"}
    assert fake.metrics["pass_rate"] == 0.9
    assert fake.started and fake.ended


def test_exception_propagates_and_ends(monkeypatch: Any) -> None:
    """Исключение в теле пробрасывается, но end_run всё равно вызван."""
    monkeypatch.setenv(ENV_FLAG, "1")
    fake = _FakeMlflow()
    with pytest.raises(RuntimeError), track_run("boom", mlflow_module=fake):
        raise RuntimeError("body")
    assert fake.ended


def test_enabled_via_tracking_uri(monkeypatch: Any) -> None:
    """MLFLOW_TRACKING_URI (без флага) включает трекинг."""
    monkeypatch.delenv(ENV_FLAG, raising=False)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "file:///tmp/mlruns")
    assert tracking_enabled() is True


def test_recorder_swallows_write_errors() -> None:
    """Ошибка записи в mlflow не роняет eval (soft-degradation)."""
    recorder = MlflowRecorder(_FailingMlflow())
    recorder.log_params({"a": 1})
    recorder.log_metrics({"m": 1.0})
