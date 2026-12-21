"""MLflow-трекинг eval с soft-degradation (METRICS-0.3).

Порт паттерна thefeelingsdiary/ptcg: MLflow — observability, не источник
истины. Если трекинг выключен или MLflow недоступен, все вызовы становятся
no-op и никогда не роняют eval и гейты.

Включение:
- ``ITSF_MLFLOW=0|false|no|off`` — принудительно выключено (no-op);
- ``ITSF_MLFLOW=1|true|yes|on`` — включено (если ``import mlflow`` удался);
- иначе включено, только если задан ``MLFLOW_TRACKING_URI``;
- mlflow не установлен/сломан — no-op.

Selftest (не требует mlflow)::

    python3 scripts/mlflow_tracker.py --selftest
"""

from __future__ import annotations

import importlib
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol

EXPERIMENT = "idea-to-spec-eval"
ENV_FLAG = "ITSF_MLFLOW"
_DISABLED_VALUES = {"0", "false", "no", "off"}
_ENABLED_VALUES = {"1", "true", "yes", "on"}


class Recorder(Protocol):
    """Что умеет записывать трекер: параметры и метрики прогона."""

    def log_params(self, params: dict[str, Any]) -> None: ...

    def log_metrics(self, metrics: dict[str, float]) -> None: ...


class NullRecorder:
    """Заглушка: никуда не пишет (mlflow выключен или недоступен)."""

    def log_params(self, params: dict[str, Any]) -> None:
        _ = params

    def log_metrics(self, metrics: dict[str, float]) -> None:
        _ = metrics


class MlflowRecorder:
    """Тонкая обёртка над mlflow: глотает ошибки записи, не роняя eval."""

    def __init__(self, mlflow: Any) -> None:
        self._mlflow = mlflow

    def log_params(self, params: dict[str, Any]) -> None:
        try:
            self._mlflow.log_params({key: str(value) for key, value in params.items()})
        except Exception as exc:
            print(f"[mlflow] log_params пропущен: {exc}")

    def log_metrics(self, metrics: dict[str, float]) -> None:
        try:
            self._mlflow.log_metrics({key: float(value) for key, value in metrics.items()})
        except Exception as exc:
            print(f"[mlflow] log_metrics пропущен: {exc}")


def tracking_enabled() -> bool:
    """Включён ли трекинг по переменным окружения.

    Returns:
        True — трекинг включён; False — no-op.
    """
    value = os.environ.get(ENV_FLAG, "").strip().lower()
    if value in _DISABLED_VALUES:
        return False
    if value in _ENABLED_VALUES:
        return True
    return bool(os.environ.get("MLFLOW_TRACKING_URI", "").strip())


def import_mlflow() -> Any | None:
    """Ленивый импорт mlflow; None, если пакет недоступен.

    Returns:
        Модуль mlflow или None.
    """
    try:
        return importlib.import_module("mlflow")
    except Exception:
        return None


@contextmanager
def track_run(
    run_name: str,
    params: dict[str, Any] | None = None,
    *,
    experiment: str = EXPERIMENT,
    mlflow_module: Any | None = None,
) -> Iterator[Recorder]:
    """Логирует прогон в MLflow; no-op при выключенном/недоступном MLflow.

    Args:
        run_name: Имя прогона.
        params: Параметры прогона.
        experiment: Имя эксперимента MLflow.
        mlflow_module: Точка внедрения для тестов (фейковый mlflow).

    Yields:
        Recorder — реальный или NullRecorder.
    """
    if not tracking_enabled():
        yield NullRecorder()
        return
    module = mlflow_module if mlflow_module is not None else import_mlflow()
    if module is None:
        yield NullRecorder()
        return

    started = False
    try:
        module.set_experiment(experiment)
        module.start_run(run_name=run_name)
        started = True
    except Exception as exc:
        print(f"[mlflow] трекинг недоступен: {exc}")

    if not started:
        yield NullRecorder()
        return

    recorder = MlflowRecorder(module)
    if params:
        recorder.log_params(params)
    try:
        yield recorder
    finally:
        try:
            module.end_run()
        except Exception as exc:
            print(f"[mlflow] end_run пропущен: {exc}")


class _FakeMlflow:
    """Фейковый mlflow для selftest: пишет вызовы в поля."""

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


def _restore(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def selftest() -> None:
    """Проверка no-op и логирования без установленного mlflow."""
    prev_flag = os.environ.get(ENV_FLAG)
    prev_uri = os.environ.get("MLFLOW_TRACKING_URI")
    try:
        os.environ.pop(ENV_FLAG, None)
        os.environ.pop("MLFLOW_TRACKING_URI", None)
        assert tracking_enabled() is False, "по умолчанию трекинг должен быть выключен"

        os.environ[ENV_FLAG] = "0"
        disabled = _FakeMlflow()
        with track_run("off", {"a": 1}, mlflow_module=disabled) as recorder:
            assert isinstance(recorder, NullRecorder)
            recorder.log_metrics({"m": 1.0})
        assert disabled.calls == [], disabled.calls

        os.environ[ENV_FLAG] = "1"
        fake = _FakeMlflow()
        with track_run("run", {"device": "cpu"}, mlflow_module=fake) as recorder:
            recorder.log_metrics({"pass_rate": 0.9})
        assert fake.experiment == EXPERIMENT, fake.experiment
        assert fake.params == {"device": "cpu"}, fake.params
        assert fake.metrics["pass_rate"] == 0.9
        assert fake.started and fake.ended, fake.calls

        os.environ[ENV_FLAG] = "1"
        boom = _FakeMlflow()
        raised = False
        try:
            with track_run("boom", mlflow_module=boom):
                raise RuntimeError("body")
        except RuntimeError:
            raised = True
        assert raised, "исключение тела проглочено"
        assert boom.ended, boom.calls

        os.environ.pop(ENV_FLAG, None)
        os.environ["MLFLOW_TRACKING_URI"] = "file:///tmp/mlruns"
        assert tracking_enabled() is True, "MLFLOW_TRACKING_URI должен включать трекинг"
    finally:
        _restore(ENV_FLAG, prev_flag)
        _restore("MLFLOW_TRACKING_URI", prev_uri)
    print("selftest: OK")


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — selftest прошёл; 2 — неверные аргументы.
    """
    args = argv if argv is not None else sys.argv[1:]
    if "--selftest" in args:
        selftest()
        return 0
    print("использование: python3 scripts/mlflow_tracker.py --selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main())
