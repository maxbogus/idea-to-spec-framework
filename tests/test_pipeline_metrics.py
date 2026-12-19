"""Метрики прогона и журнал стадий (L3-0.4).

Проверяется на фейковом транспорте модели (`ModelReply` с токенами):

- заполнены все 9 обязательных метрик из `session_analytics.REQUIRED_METRICS`;
- `session_analytics.main` печатает сводку без прочерков (нет «не заполнено»);
- журнал стадий: этап, роль, токены, секунды;
- `run-report.md` получает §«Журнал стадий» и §«Итерации и повторы».
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from session_analytics import (
    REQUIRED_METRICS,
    missing_metrics,
    parse_metrics,
    summarize_run,
)
from session_analytics import (
    main as session_analytics_main,
)

from idea_to_spec import pipeline
from idea_to_spec.gate_checklists import gate_spec
from idea_to_spec.paths import REPO_ROOT


def _mock_answers() -> dict[str, Any]:
    """Валидные ответы ролей из детерминированного replayer'а."""
    from test_e2e_pipeline import _mock_answers as answers

    return answers()


def _contract(role: str) -> dict[str, Any]:
    """Минимальный контракт роли."""
    return {"role": role, "mode": "auto", "input": "идея продукта"}


def _role_of(prompt: str) -> str:
    """Вытащить id роли из промпта («Роль: <id>.»)."""
    marker = "Роль: "
    start = prompt.find(marker) + len(marker)
    return prompt[start : prompt.find(".", start)].strip()


def _reply_model(
    answers: dict[str, Any],
    *,
    model: str = "qwen3:8b",
    tokens_in: int = 1200,
    tokens_out: int = 800,
) -> Any:
    """Фейковая модель с метаданными (токены, тег модели)."""

    def call(prompt: str) -> pipeline.ModelReply:
        role = _role_of(prompt)
        return pipeline.ModelReply(
            text=json.dumps(answers[role], ensure_ascii=False),
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )

    return call


def _gate_json(gate: str, fail_id: str = "") -> str:
    """Валидный JSON вердикта гейта; `fail_id` — проваленный пункт."""
    spec = gate_spec(gate, REPO_ROOT)
    checks = [
        {
            "id": item.id,
            "status": "fail" if item.id == fail_id else "pass",
            "evidence": "нет подтверждения" if item.id == fail_id else "подтверждено",
        }
        for item in spec.items
    ]
    missing = [fail_id] if fail_id else []
    return json.dumps(
        {
            "gate": gate,
            "status": "failed" if missing else "passed",
            "checks": checks,
            "missing": missing,
            "return_to": spec.return_to[0] if missing else "",
        },
        ensure_ascii=False,
    )


def _run_basic(
    monkeypatch: pytest.MonkeyPatch,
    run_dir: Path,
    *,
    gate_model: Any = None,
) -> pipeline.PipelineRun:
    """Прогнать продукт-менеджера через конвейер с фейковой моделью."""
    monkeypatch.setattr(pipeline, "write_run", lambda run_dir, answers, root=REPO_ROOT, *, overwrite=False: [])
    return pipeline.run_pipeline(
        run_dir,
        {"product-manager": _contract("product-manager")},
        call_model=_reply_model(_mock_answers()),
        gate_model=gate_model,
    )


# --- метрики -----------------------------------------------------------------


def test_collect_metrics_fills_all_required(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Собраны все 9 обязательных метрик, ни одной заглушки."""
    run = _run_basic(monkeypatch, tmp_path / "run")
    metrics = pipeline.collect_metrics(run, tmp_path / "run", root=REPO_ROOT)
    assert set(REQUIRED_METRICS) <= set(metrics), sorted(set(REQUIRED_METRICS) - set(metrics))
    assert missing_metrics(metrics) == []
    assert metrics["model"] == "qwen3:8b"
    assert metrics["tokens_in"] == "1200"
    assert metrics["tokens_out"] == "800"
    assert metrics["cost_usd"] == "0"


def test_stage_journal_records_stage_role_tokens_seconds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Журнал стадий: этап, роль, токены, секунды."""
    run = _run_basic(monkeypatch, tmp_path / "run")
    entries = [entry for entry in run.stages if entry.role == "product-manager"]
    assert entries, "нет записи журнала стадий по product-manager"
    entry = entries[0]
    assert entry.stage == "business"
    assert entry.tokens_in == 1200
    assert entry.tokens_out == 800
    assert entry.seconds >= 0.0


# --- run-report.md -----------------------------------------------------------


def test_write_run_report_fills_metrics_and_analytics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Метрики в run-report читаются analytics без «не заполнено»."""
    run_dir = tmp_path / "run"
    run = _run_basic(monkeypatch, run_dir)
    pipeline.write_run_report(run_dir, run, root=REPO_ROOT)

    metrics = summarize_run(run_dir)
    assert missing_metrics(metrics) == []

    code = session_analytics_main(["session_analytics.py", str(run_dir)])
    assert code == 0
    out = capsys.readouterr().out
    assert "не заполнено" not in out
    for name in REQUIRED_METRICS:
        assert f"{name}: —" not in out


def test_run_report_has_stage_journal_and_iterations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """После прогона с гейтом отчёт содержит журнал стадий и итерации."""
    run_dir = tmp_path / "run"
    run = _run_basic(
        monkeypatch, run_dir, gate_model=lambda prompt: _gate_json("BA-gate", fail_id="BA-01")
    )
    pipeline.write_run_report(run_dir, run, root=REPO_ROOT)
    text = (run_dir / "run-report.md").read_text(encoding="utf-8")
    assert "## Журнал стадий" in text
    assert "product-manager" in text
    assert "## Итерации и повторы" in text
    assert "BA-gate" in text
    parsed_metrics = parse_metrics(text)
    assert set(REQUIRED_METRICS) <= set(parsed_metrics)
