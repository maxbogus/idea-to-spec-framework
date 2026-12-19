"""Цикл гейтов с возвратом на доработку (L3-0.3).

Проверяется на фейковом транспорте модели:

- вызов роли `gate-reviewer` несёт чеклист во входе (`render_gate_input`),
  а не в промпте роли;
- провал гейта возвращает прогон на этап из `return_to`, попыток не больше
  двух;
- все попытки попадают в журнал прогона (BA-gate ×2 — факт, а не шум).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec import pipeline
from idea_to_spec.gate_checklists import gate_spec, render_gate_input
from idea_to_spec.paths import REPO_ROOT


def _mock_answers() -> dict[str, Any]:
    """Валидные ответы ролей из детерминированного replayer'а."""
    from test_e2e_pipeline import _mock_answers as answers

    return answers()


def _gate_json(gate: str, fail_id: str = "") -> str:
    """Собрать валидный JSON вердикта гейта; `fail_id` — проваленный пункт."""
    spec = gate_spec(gate, REPO_ROOT)
    checks: list[dict[str, Any]] = []
    for item in spec.items:
        if item.id == fail_id:
            checks.append({"id": item.id, "status": "fail", "evidence": "нет подтверждения"})
        else:
            checks.append({"id": item.id, "status": "pass", "evidence": "подтверждено"})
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


def _contract(role: str) -> dict[str, Any]:
    """Минимальный контракт роли."""
    return {"role": role, "mode": "auto", "input": "идея продукта"}


def _role_model(answers: dict[str, Any], calls: list[str]) -> Any:
    """Фейковая модель ролей: определяет роль по промпту и отдаёт её ответ."""

    def call(prompt: str) -> str:
        marker = "Роль: "
        start = prompt.find(marker) + len(marker)
        role = prompt[start : prompt.find(".", start)].strip()
        calls.append(role)
        return json.dumps(answers[role], ensure_ascii=False)

    return call


# --- гейт: чеклист во входе ------------------------------------------------


def test_gate_prompt_carries_render_gate_input(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Чеклист гейта — во входе (`render_gate_input`), а не в промпте роли."""
    monkeypatch.setattr(pipeline, "write_run", lambda run_dir, answers, root=REPO_ROOT, *, overwrite=False: [])
    answers = _mock_answers()
    seen: list[str] = []

    def gate_model(prompt: str) -> str:
        seen.append(prompt)
        return _gate_json("BA-gate")

    run = pipeline.run_pipeline(
        tmp_path / "run",
        {"product-manager": _contract("product-manager")},
        call_model=lambda prompt: json.dumps(answers["product-manager"], ensure_ascii=False),
        gate_model=gate_model,
    )
    assert seen, "гейт не вызван"
    assert render_gate_input("BA-gate", REPO_ROOT) in seen[0]
    role_prompt = (REPO_ROOT / "prompts" / "roles" / "gate-reviewer.md").read_text(encoding="utf-8")
    assert "- BA-01 —" not in role_prompt
    assert run.journal[0].status == "passed"


# --- гейт: возврат на доработку и потолок попыток --------------------------


def test_gate_failure_returns_to_stage_and_retries(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Провал гейта возвращает на `return_to` и повторяет этап (≤ 2 попыток)."""
    monkeypatch.setattr(pipeline, "write_run", lambda run_dir, answers, root=REPO_ROOT, *, overwrite=False: [])
    answers = _mock_answers()
    role_calls: list[str] = []
    gate_calls: list[str] = []

    def gate_model(prompt: str) -> str:
        gate_calls.append(prompt)
        if len(gate_calls) == 1:
            return _gate_json("BA-gate", fail_id="BA-01")
        return _gate_json("BA-gate")

    run = pipeline.run_pipeline(
        tmp_path / "run",
        {
            "product-manager": _contract("product-manager"),
            "business-analyst": _contract("business-analyst"),
        },
        call_model=_role_model(answers, role_calls),
        gate_model=gate_model,
    )
    assert [a.status for a in run.journal] == ["failed", "passed"]
    assert [a.attempt for a in run.journal] == [1, 2]
    assert run.journal[0].missing == ("BA-01",)
    assert run.journal[0].return_to == "business"
    assert role_calls.count("product-manager") == 2


def test_gate_attempts_are_capped_at_two(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Гейт не крутит прогон вечно: после двух провалов цикл остановлен."""
    monkeypatch.setattr(pipeline, "write_run", lambda run_dir, answers, root=REPO_ROOT, *, overwrite=False: [])
    answers = _mock_answers()
    role_calls: list[str] = []
    gate_calls: list[str] = []

    def gate_model(prompt: str) -> str:
        gate_calls.append(prompt)
        return _gate_json("BA-gate", fail_id="BA-01")

    run = pipeline.run_pipeline(
        tmp_path / "run",
        {
            "product-manager": _contract("product-manager"),
            "designer": _contract("designer"),
        },
        call_model=_role_model(answers, role_calls),
        gate_model=gate_model,
    )
    assert len(run.journal) == 2
    assert [a.status for a in run.journal] == ["failed", "failed"]
    assert "designer" not in role_calls, "после потолка попыток прогон должен встать"


# --- гейт: машинные вердикты -------------------------------------------------


def test_gate_merges_machine_verdicts(tmp_path: Path) -> None:
    """Машинный пункт (BA-04) решает код, а не модель — как в эталоне auto-006."""
    from idea_to_spec.artifact_writer import write_run

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_run(run_dir, _mock_answers())

    def gate_model(prompt: str) -> str:
        # Модель ошибочно валит машинный пункт BA-04.
        return _gate_json("BA-gate", fail_id="BA-04")

    attempt = pipeline._gate_attempt("BA-gate", run_dir, gate_model, REPO_ROOT, 1)

    assert attempt.status == "passed"
    assert "BA-04" not in attempt.missing
