"""Контракты новых проверок `check_run.py`: NFR, негативные AC, ADR.

Проверки условны по формату: они включаются только когда в шапке таблицы есть
новая колонка (`Мера / Порог`, `Негативный сценарий (BDD)`, `Статус` в ADR).
Так golden-прогоны старого формата не ломаются, а шаблон задаёт новый уровень.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from check_run import check_run
from idea_to_spec.paths import REPO_ROOT
from itsf_taskhub import plan_problems


def _write(path: Path, text: str) -> None:
    """Записать файл прогона."""

    path.write_text(text, encoding="utf-8")


def test_nfr_measure_column_requires_value(tmp_path: Path) -> None:
    """Пустая «Мера / Порог» — проблема."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "nonfunctional-requirements.md",
        "| ID | Категория | Требование | Мера / Порог | Метод проверки |\n"
        "|---|---|---|---|---|\n"
        "| NFR-1 | performance | быстрый отклик |  | нагрузочный тест |\n",
    )
    problems = check_run(run)
    assert any("NFR-1" in problem and "мер" in problem for problem in problems), problems


def test_nfr_measure_filled_passes(tmp_path: Path) -> None:
    """Заполненная мера и метод — проблемы нет."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "nonfunctional-requirements.md",
        "| ID | Категория | Требование | Мера / Порог | Метод проверки |\n"
        "|---|---|---|---|---|\n"
        "| NFR-1 | performance | отклик | p95 ≤ 300 мс | нагрузочный тест |\n",
    )
    problems = check_run(run)
    assert not any("NFR-1" in problem and "мер" in problem for problem in problems), problems


def test_nfr_without_measure_column_is_ignored(tmp_path: Path) -> None:
    """Старый формат без колонки меры не проверяется."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "nonfunctional-requirements.md",
        "| ID | Категория | Требование | Как проверяем |\n"
        "|---|---|---|---|\n"
        "| NFR-1 | performance | отклик |  |\n",
    )
    problems = check_run(run)
    assert not any("NFR-1" in problem and "мер" in problem for problem in problems), problems


def test_negative_acceptance_column_requires_value(tmp_path: Path) -> None:
    """Пустой негативный сценарий — проблема."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "functional-requirements.md",
        "| ID | Требование | Источник | Критерий приёмки (BDD) | "
        "Негативный сценарий (BDD) |\n"
        "|---|---|---|---|---|\n"
        "| FR-1 | x | BR-1 | AC-1. Given a, When b, Then c |  |\n",
    )
    problems = check_run(run)
    assert any("FR-1" in problem and "негатив" in problem for problem in problems), problems


def test_negative_acceptance_filled_passes(tmp_path: Path) -> None:
    """Заполненный негативный сценарий — проблемы нет."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "functional-requirements.md",
        "| ID | Требование | Источник | Критерий приёмки (BDD) | "
        "Негативный сценарий (BDD) |\n"
        "|---|---|---|---|---|\n"
        "| FR-1 | x | BR-1 | AC-1. Given a, When b, Then c | "
        "AC-2. Given a, When b fails, Then error |\n",
    )
    problems = check_run(run)
    assert not any("FR-1" in problem and "негатив" in problem for problem in problems), problems


def test_vague_word_in_acceptance_is_reported(tmp_path: Path) -> None:
    """Стоп-слово в критерии приёмки — проблема."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "functional-requirements.md",
        "| ID | Требование | Источник | Критерий приёмки (BDD) | "
        "Негативный сценарий (BDD) |\n"
        "|---|---|---|---|---|\n"
        "| FR-1 | x | BR-1 | AC-1. Given a, When b, Then c | "
        "AC-2. Given a, When b fails, Then быстро сообщаем |\n",
    )
    problems = check_run(run)
    assert any("FR-1" in problem and "быстро" in problem for problem in problems), problems


def test_adr_requires_two_alternatives(tmp_path: Path) -> None:
    """Меньше двух альтернатив в ADR — проблема."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "spec.md",
        "## 10. ADR\n\n"
        "| ID | Решение | Контекст | Статус | "
        "Рассмотренные альтернативы (Pros/Cons) | Последствия |\n"
        "|---|---|---|---|---|---|\n"
        "| ADR-1 | x | y | Accepted | 1. Вариант А (+/−) | z |\n",
    )
    problems = check_run(run)
    assert any("ADR-1" in problem and "альтернатив" in problem for problem in problems), problems


def test_adr_valid_passes(tmp_path: Path) -> None:
    """Две альтернативы, статус и последствия — проблемы нет."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "spec.md",
        "## 10. ADR\n\n"
        "| ID | Решение | Контекст | Статус | "
        "Рассмотренные альтернативы (Pros/Cons) | Последствия |\n"
        "|---|---|---|---|---|---|\n"
        "| ADR-1 | x | y | Accepted | 1. Вариант А (+/−)<br>2. Вариант Б (+/−) | z |\n",
    )
    problems = check_run(run)
    assert not any("ADR-1" in problem for problem in problems), problems


def test_adr_without_status_column_is_ignored(tmp_path: Path) -> None:
    """Старый ADR без статуса не проверяется."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "spec.md",
        "## 10. ADR\n\n"
        "| ID | Решение | Контекст | Рассмотренные альтернативы (Pros/Cons) | "
        "Последствия |\n"
        "|---|---|---|---|---|\n"
        "| ADR-1 | x | y | нужен ревью | z |\n",
    )
    problems = check_run(run)
    assert not any("ADR-1" in problem for problem in problems), problems


def test_adr_invalid_status_is_reported(tmp_path: Path) -> None:
    """Неизвестный статус ADR — проблема."""

    run = tmp_path / "run"
    run.mkdir()
    _write(
        run / "spec.md",
        "## 10. ADR\n\n"
        "| ID | Решение | Контекст | Статус | "
        "Рассмотренные альтернативы (Pros/Cons) | Последствия |\n"
        "|---|---|---|---|---|---|\n"
        "| ADR-1 | x | y | Maybe | 1. А<br>2. Б | z |\n",
    )
    problems = check_run(run)
    assert any("ADR-1" in problem and "статус" in problem for problem in problems), problems


#: План прогона: одна задача, ссылающаяся на FR-1.
def _plan(task_id: str = "T-1", refs: list[str] | None = None) -> dict[str, Any]:
    """Минимальный валидный `plan.json` для проверок гейта."""

    return {
        "tasks": [
            {
                "id": task_id,
                "title": "API заметок",
                "estimate_hours": 8,
                "requirement_refs": ["FR-1"] if refs is None else refs,
                "wbs_ref": "WBS-1",
            }
        ],
        "planning": {
            "wbs": [{"id": "WBS-1", "name": "Реализация", "level": 1, "parent": None}],
        },
    }


#: Матрица в старом формате: колонки задачи нет, план не требуется.
LEGACY_MATRIX = (
    "| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент |\n"
    "|---|---|---|---|---|\n"
    "| G-1 | BR-1 | FR-1 | AC-1 | клиент |\n"
)
#: Матрица в новом формате: задача T-1 обязана быть в плане.
TASK_MATRIX = (
    "| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент "
    "| Задача (T-*) | Коммит / тест | Статус |\n"
    "|---|---|---|---|---|---|---|---|\n"
    "| G-1 | BR-1 | FR-1 | AC-1 | клиент | T-1 |  | draft |\n"
)
#: FR и BR для кросс-проверки ссылок плана.
FR_TABLE = "| ID | Требование | Источник |\n|---|---|---|\n| FR-1 | x | BR-1 |\n"
BR_TABLE = "| ID | Требование | Источник |\n|---|---|---|\n| BR-1 | x | src |\n"


def _run_with(tmp_path: Path, trac: str, plan: dict[str, Any] | None) -> Path:
    """Прогон с матрицей и (опционально) планом."""

    run = tmp_path / "run"
    run.mkdir()
    _write(run / "functional-requirements.md", FR_TABLE)
    _write(run / "business-requirements.md", BR_TABLE)
    _write(run / "traceability-matrix.md", trac)
    if plan is not None:
        _write(run / "plan.json", json.dumps(plan))
    return run


def _plan_findings(run: Path) -> list[str]:
    """Только проблемы, порождённые проверкой плана."""

    return [problem for problem in check_run(run) if "plan.json" in problem]


def test_plan_is_not_required_without_task_column(tmp_path: Path) -> None:
    """Старый формат матрицы: план не требуется, и это не ошибка."""

    run = _run_with(tmp_path, LEGACY_MATRIX, None)

    assert _plan_findings(run) == []


def test_plan_is_required_when_matrix_has_task_column(tmp_path: Path) -> None:
    """Колонка задачи есть, плана нет — требование не привязано к работе."""

    run = _run_with(tmp_path, TASK_MATRIX, None)

    assert any("отсутствует" in problem for problem in _plan_findings(run))


def test_matrix_task_missing_from_plan_is_reported(tmp_path: Path) -> None:
    """Матрица ссылается на T-1, которого в плане нет."""

    run = _run_with(tmp_path, TASK_MATRIX, _plan("T-9"))

    assert any("T-1" in problem and "нет в plan.json" in problem for problem in _plan_findings(run))


def test_plan_with_unknown_requirement_ref_is_reported(tmp_path: Path) -> None:
    """План закрывает FR-99, которого нет в артефактах."""

    run = _run_with(tmp_path, TASK_MATRIX, _plan(refs=["FR-99"]))

    assert any("FR-99" in problem for problem in _plan_findings(run))


def test_consistent_plan_has_no_plan_problems(tmp_path: Path) -> None:
    """Согласованный план не даёт проблем плана."""

    run = _run_with(tmp_path, TASK_MATRIX, _plan())

    assert _plan_findings(run) == []


def test_plan_template_is_valid() -> None:
    """`templates/plan.json` — эталон, который проходит собственные правила."""

    data = json.loads((REPO_ROOT / "templates" / "plan.json").read_text(encoding="utf-8"))

    assert plan_problems(data) == []

