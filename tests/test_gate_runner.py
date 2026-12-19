"""Слияние вердиктов, ремонт контракта и детектор evidence — E2E-GATES-0.5.

Проверяется на фейковом транспорте модели: `run_gate` принимает `call_model`,
поэтому живой Ollama не нужен. Фиксируется три инварианта:

- машинный статус кода побеждает вердикт модели (ложный провал снят, настоящий
  провал пойман);
- нарушение контракта — один ремонтный повтор с домен-подсказкой; если не
  помогло, ошибка видна как проблема (а не тихий пропуск);
- провал с цитатой-подтверждением в `evidence` ловится детектором.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from idea_to_spec.gate_checklists import gate_spec
from idea_to_spec.gate_runner import (
    GATE_REPAIR_SUFFIX,
    detect_evidence_contradictions,
    merge_verdicts,
    run_gate,
)
from idea_to_spec.paths import REPO_ROOT


def _model_payload(
    gate: str,
    fails: tuple[str, ...] = (),
    nas: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Собрать валидный ответ модели по чеклисту гейта."""
    spec = gate_spec(gate, REPO_ROOT)
    checks: list[dict[str, Any]] = []
    for item in spec.items:
        if item.id in fails:
            checks.append({"id": item.id, "status": "fail", "evidence": "в артефактах нет"})
        elif item.id in nas:
            checks.append(
                {"id": item.id, "status": "na", "reason": "не применимо", "evidence": ""}
            )
        else:
            checks.append({"id": item.id, "status": "pass", "evidence": "подтверждено"})
    missing = sorted(fails)
    return {
        "gate": gate,
        "status": "failed" if missing else "passed",
        "checks": checks,
        "missing": missing,
        "return_to": spec.return_to[0] if missing else "",
    }


def _text(payload: dict[str, Any]) -> str:
    """JSON-текст ответа модели."""
    return json.dumps(payload, ensure_ascii=False)


def _fake(responses: list[str]) -> Callable[[str], str]:
    """Фейковый транспорт: по одному ответу на вызов."""
    queue = iter(responses)
    return lambda prompt: next(queue)


def _by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Карта «id → запись checks»."""
    return {str(check["id"]): check for check in payload["checks"]}


def test_merge_machine_pass_overrides_model_false_fail() -> None:
    """Модель сказала fail на машинном пункте, код — pass: побеждает код."""
    model = _model_payload("BA-gate", fails=("BA-04",))
    machine = {"BA-04": ("pass", ""), "BA-09": ("pass", "")}
    merged, problems, overrides = merge_verdicts("BA-gate", model, machine)
    assert merged is not None
    assert problems == []
    assert merged["status"] == "passed"
    assert merged["missing"] == []
    assert _by_id(merged)["BA-04"]["status"] == "pass"
    assert any("BA-04" in line and "fail → код pass" in line for line in overrides)


def test_merge_machine_fail_overrides_model_pass() -> None:
    """Модель пропустила дефект (pass), код нашёл fail: вердикт — failed."""
    model = _model_payload("BA-gate")
    machine = {"BA-04": ("fail", "jtbd.md пуст"), "BA-09": ("pass", "")}
    merged, problems, overrides = merge_verdicts("BA-gate", model, machine)
    assert merged is not None
    assert problems == []
    assert merged["status"] == "failed"
    assert merged["missing"] == ["BA-04"]
    assert merged["return_to"] == "business"
    assert any("BA-04" in line and "pass → код fail" in line for line in overrides)


def test_merge_semantic_item_stays_with_model() -> None:
    """Семантический пункт берётся у модели; машинные — у кода."""
    model = _model_payload("SA-gate", fails=("SA-01",))
    machine = {
        "SA-02": ("pass", ""),
        "SA-06": ("pass", ""),
        "SA-07": ("na", ""),
        "SA-09": ("pass", ""),
        "SA-10": ("pass", ""),
    }
    merged, _problems, _overrides = merge_verdicts("SA-gate", model, machine)
    assert merged is not None
    assert _by_id(merged)["SA-01"]["status"] == "fail"
    assert merged["missing"] == ["SA-01"]


def test_merge_reports_contract_problem_on_dropped_item() -> None:
    """Пропущенный пункт — проблема контракта, а не тихий результат."""
    model = _model_payload("BA-gate")
    model["checks"] = model["checks"][:-1]
    merged, problems, _overrides = merge_verdicts("BA-gate", model, {})
    assert merged is not None
    assert problems


def test_detect_evidence_contradiction_flags_quote_under_fail() -> None:
    """fail + evidence цитирует подтверждение — противоречие."""
    payload = {
        "checks": [
            {
                "id": "BA-01",
                "status": "fail",
                "evidence": "в brief.md строка `problem statement` подтверждает пункт",
            }
        ]
    }
    problems = detect_evidence_contradictions(payload)
    assert any("BA-01" in problem for problem in problems)


def test_detect_evidence_ignores_negated_or_pass() -> None:
    """Отрицание в evidence и статус pass — не противоречие."""
    negated = {
        "checks": [
            {"id": "BA-01", "status": "fail", "evidence": "в brief.md нет problem statement"}
        ]
    }
    assert detect_evidence_contradictions(negated) == []
    passed = {
        "checks": [{"id": "BA-01", "status": "pass", "evidence": "`problem statement` есть"}]
    }
    assert detect_evidence_contradictions(passed) == []


def test_run_gate_valid_first_attempt() -> None:
    """Валидный ответ с первой попытки — один вызов, без ремонта."""
    result = run_gate("BA-gate", {"brief.md": "x"}, _fake([_text(_model_payload("BA-gate"))]))
    assert result.attempts == 1
    assert result.payload is not None
    assert result.problems == []


def test_run_gate_normalizes_derived_fields_from_checks() -> None:
    """checks[] полон, но missing/status расходятся — пересобираем из checks[]."""
    payload = _model_payload("BA-gate")
    payload["status"] = "failed"
    payload["missing"] = ["BA-01"]
    payload["return_to"] = "business"

    result = run_gate("BA-gate", "x", _fake([_text(payload), _text(payload)]))

    assert result.problems == []
    assert result.payload is not None
    assert result.payload["status"] == "passed"


def test_run_gate_repairs_contract_once() -> None:
    """Нарушение контракта → один ремонт с домен-подсказкой, затем успех."""
    bad = _model_payload("BA-gate", nas=("BA-04",))  # na на обязательном пункте
    good = _model_payload("BA-gate")
    prompts: list[str] = []

    def fake(prompt: str) -> str:
        prompts.append(prompt)
        return _text(bad) if len(prompts) == 1 else _text(good)

    result = run_gate("BA-gate", "x", fake)
    assert result.attempts == 2
    assert GATE_REPAIR_SUFFIX in prompts[1]
    assert result.payload is not None
    assert result.problems == []


def test_run_gate_repair_prompt_names_the_problem() -> None:
    """Ремонтный повтор называет конкретную ошибку контракта (какой id пропущен)."""
    bad = _model_payload("BA-gate")
    bad["checks"] = [check for check in bad["checks"] if check["id"] != "BA-09"]
    prompts: list[str] = []

    def fake(prompt: str) -> str:
        prompts.append(prompt)
        return _text(bad) if len(prompts) == 1 else _text(_model_payload("BA-gate"))

    result = run_gate("BA-gate", "x", fake)
    assert result.attempts == 2
    assert "в checks нет пунктов: BA-09" in prompts[1]


def test_run_gate_fills_missing_checks_from_followup() -> None:
    """Модель пропустила пункт в checks[] — добор только пропущенных id."""
    bad = _model_payload("BA-gate")
    bad["checks"] = [check for check in bad["checks"] if check["id"] != "BA-09"]
    good = _model_payload("BA-gate")
    extra = {"checks": [check for check in good["checks"] if check["id"] == "BA-09"]}
    replies = [_text(bad), _text(bad), _text(extra)]
    prompts: list[str] = []

    def fake(prompt: str) -> str:
        prompts.append(prompt)
        return replies[len(prompts) - 1]

    result = run_gate("BA-gate", "x", fake)

    assert result.attempts == 3
    assert result.payload is not None
    assert result.problems == []
    assert "BA-09" in prompts[2]


def test_run_gate_contract_error_is_visible() -> None:
    """Ремонт не помог — ошибка контракта видна как проблема, а не пропуск."""
    bad = _model_payload("BA-gate", nas=("BA-04",))
    result = run_gate("BA-gate", "x", _fake([_text(bad), _text(bad)]))
    assert result.attempts == 2
    assert not result.ok
    assert result.problems


def test_run_gate_merges_machine_verdicts() -> None:
    """Ложный провал машинного пункта снят слиянием — гейт passed."""
    model = _model_payload("BA-gate", fails=("BA-04",))
    machine = {"BA-04": ("pass", ""), "BA-09": ("pass", "")}
    result = run_gate("BA-gate", "x", _fake([_text(model)]), machine_verdicts=machine)
    assert result.payload is not None
    assert result.payload["status"] == "passed"
    assert result.problems == []
    assert any("BA-04" in line for line in result.overrides)


def test_run_gate_detects_evidence_contradiction() -> None:
    """Провал с цитатой-подтверждением проходит контракт, но ловится детектором."""
    model = _model_payload("SA-gate")
    for check in model["checks"]:
        if check["id"] == "SA-01":
            check["status"] = "fail"
            check["evidence"] = "в use-cases.md строка `UC-1` подтверждает пункт"
            break
    spec = gate_spec("SA-gate", REPO_ROOT)
    model["status"] = "failed"
    model["missing"] = ["SA-01"]
    model["return_to"] = spec.return_to[0]
    machine = {
        "SA-02": ("pass", ""),
        "SA-06": ("pass", ""),
        "SA-07": ("na", ""),
        "SA-09": ("pass", ""),
        "SA-10": ("pass", ""),
    }
    result = run_gate("SA-gate", "x", _fake([_text(model)]), machine_verdicts=machine)
    assert result.payload is not None
    assert any(
        "SA-01" in problem and "подтверждение" in problem for problem in result.problems
    )
    assert not result.ok
