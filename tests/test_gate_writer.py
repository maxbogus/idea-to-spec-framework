"""Писатель гейтов: раздел «Гейты» и «Долг гейта» — E2E-GATES-0.6.

Зачем. Вердикт должен попасть в файл, иначе его некому проверять. Раздел
«Гейты» в `validation-report.md` уже есть в шаблоне, а `check_run` его умеет
читать — не хватало производителя. Здесь фиксируется:

- `write_run(..., gate_verdicts)` пишет §«Гейты» в `validation-report.md`
  (JSON-блоки, которые читает `check_run`, + таблица) и ту же таблицу в
  `run-report.md` — две таблицы не могут разойтись;
- «Долг гейта» показывает провал: гейт, пункты, куда возврат;
- прогон без вердиктов файлы не трогает;
- рецепты `gates`/`gates_table` реализованы.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from check_run import check_run
from idea_to_spec.artifact_writer import _render_gate_table, write_run
from idea_to_spec.gate_checklists import (
    extract_gate_payloads,
    gate_spec,
    validate_gate_payload,
)
from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.recipes import is_implemented, recipe_problems


def _valid_payload(
    gate: str,
    missing: tuple[str, ...] = (),
    na: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Собрать валидный вердикт гейта (все пункты чеклиста)."""
    spec = gate_spec(gate, REPO_ROOT)
    checks: list[dict[str, Any]] = []
    for item in spec.items:
        if item.id in missing:
            checks.append({"id": item.id, "status": "fail", "evidence": "в артефактах нет"})
        elif item.id in na:
            checks.append({"id": item.id, "status": "na", "reason": "не применимо", "evidence": ""})
        else:
            checks.append({"id": item.id, "status": "pass", "evidence": "подтверждено"})
    return {
        "gate": gate,
        "status": "failed" if missing else "passed",
        "checks": checks,
        "missing": sorted(missing),
        "return_to": spec.return_to[0] if missing else "",
    }


def _run(tmp_path: Path) -> Path:
    """Пустой каталог прогона."""
    run = tmp_path / "run"
    run.mkdir()
    return run


def test_gate_recipes_are_implemented() -> None:
    """Рецепты gates/gates_table объявлены и реализованы."""
    for recipe in ("gates", "gates_table"):
        assert is_implemented(recipe), recipe
        assert recipe_problems(recipe) == [], recipe


def test_write_run_writes_gate_section_and_contract_is_valid(tmp_path: Path) -> None:
    """§«Гейты» записан: JSON читается check_run, таблица и долг на месте."""
    run = _run(tmp_path)
    verdicts = [
        _valid_payload("BA-gate"),
        _valid_payload("SA-gate", missing=("SA-09", "SA-10")),
    ]
    written = write_run(run, {}, REPO_ROOT, gate_verdicts=verdicts)
    assert "validation-report.md" in written
    assert "run-report.md" in written

    text = (run / "validation-report.md").read_text(encoding="utf-8")
    payloads, parse_problems = extract_gate_payloads(text)
    assert parse_problems == []
    assert len(payloads) == 2
    for payload in payloads:
        assert validate_gate_payload(payload) == []

    assert "| Гейт | Статус | Проваленные пункты (id) | Куда возврат |" in text
    assert "### Долг гейта" in text
    assert "SA-gate" in text and "SA-09, SA-10" in text and "system" in text


def test_same_table_in_both_files(tmp_path: Path) -> None:
    """Таблица гейтов в validation-report и run-report — из одного источника."""
    run = _run(tmp_path)
    verdicts = [_valid_payload("BA-gate", missing=("BA-04",))]
    write_run(run, {}, REPO_ROOT, gate_verdicts=verdicts)
    table = _render_gate_table(verdicts)
    assert table in (run / "validation-report.md").read_text(encoding="utf-8")
    assert table in (run / "run-report.md").read_text(encoding="utf-8")


def test_two_calls_of_same_gate_are_two_rows(tmp_path: Path) -> None:
    """BA-gate ×2 — две строки в порядке вызовов (факт, не шум)."""
    run = _run(tmp_path)
    verdicts = [
        _valid_payload("BA-gate", missing=("BA-04",)),
        _valid_payload("BA-gate"),
    ]
    write_run(run, {}, REPO_ROOT, gate_verdicts=verdicts)
    text = (run / "validation-report.md").read_text(encoding="utf-8")
    failed_row = text.index("| BA-gate | failed | BA-04 | business |")
    passed_row = text.index("| BA-gate | passed | — | — |")
    assert failed_row < passed_row


def test_gate_debt_absent_when_all_passed(tmp_path: Path) -> None:
    """Все гейты пройдены — «Долга гейта нет»."""
    run = _run(tmp_path)
    write_run(run, {}, REPO_ROOT, gate_verdicts=[_valid_payload("BA-gate")])
    text = (run / "validation-report.md").read_text(encoding="utf-8")
    assert "Долга гейта нет" in text


def test_no_verdicts_does_not_touch_files(tmp_path: Path) -> None:
    """Без вердиктов писатель файлы гейтов не создаёт."""
    run = _run(tmp_path)
    write_run(run, {}, REPO_ROOT)
    assert not (run / "validation-report.md").exists()
    assert not (run / "run-report.md").exists()


def test_check_run_accepts_written_contract(tmp_path: Path) -> None:
    """check_run не видит нарушения контракта вердикта в записанном прогоне."""
    run = _run(tmp_path)
    write_run(run, {}, REPO_ROOT, gate_verdicts=[_valid_payload("SA-gate", na=("SA-07",))])
    problems = check_run(run)
    assert not any("validation-report" in problem for problem in problems), problems
