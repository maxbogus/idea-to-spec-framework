"""Мост AC → тесты (QUAL-0.1): скелет pytest из BDD и `test_id` в матрице.

Зачем. BDD-критерий приёмки уже пишется в `functional-requirements.md`, но не
связан с тестом: матрица не знает `test_id`, а «реализовано» держится на слове
роли. Эти тесты фиксируют генератор скелетов, отказ на неполном BDD и
проверку `check_run`: `implemented` без `test_id` — проблема.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ac_to_tests import (
    IncompleteCriterionError,
    fill_test_ids,
    generate,
    parse_criteria,
    render_skeleton,
)
from ac_to_tests import test_id as ac_test_id

from check_run import check_run

BDD = (
    "AC-1. Given пользователь вошёл в систему, When он создаёт сделку, "
    "Then сделка сохранена и видна в воронке"
)
FR_WITH_BDD = (
    "| ID | Требование | Источник | Приоритет | Критерий приёмки (BDD) |\n"
    "|---|---|---|---|---|\n"
    f"| FR-1 | x | BR-1 | P0 | {BDD} |\n"
)
BR_TABLE = "| ID | Требование | Источник |\n|---|---|---|\n| BR-1 | x | src |\n"
MATRIX_LEGACY = (
    "| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент "
    "| Задача (T-*) | Коммит / тест | Статус |\n|---|---|---|---|---|---|---|---|\n"
    "| G-1 | FR-1 | spec.md | AC-1 | test | T-1 | commit | implemented |\n"
)
MATRIX_WITH_TEST_ID = (
    "| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент "
    "| test_id | Задача (T-*) | Коммит / тест | Статус |\n|---|---|---|---|---|---|---|---|---|\n"
    "| G-1 | FR-1 | spec.md | AC-1 | test | {test_id} | T-1 | commit | implemented |\n"
)


def _run(tmp_path: Path, fr: str = FR_WITH_BDD, matrix: str | None = None) -> Path:
    """Создать минимальный прогон с FR (BDD), BR и матрицей."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "functional-requirements.md").write_text(fr, encoding="utf-8")
    (run / "business-requirements.md").write_text(BR_TABLE, encoding="utf-8")
    if matrix is not None:
        (run / "traceability-matrix.md").write_text(matrix, encoding="utf-8")
    return run


def test_generator_creates_skeleton_from_bdd(tmp_path: Path) -> None:
    """Генератор выдаёт скелет pytest: имя по id, docstring, pytest.skip."""
    run = _run(tmp_path)
    written = generate(run)
    assert {p.name for p in written} == {"test_AC_1.py"}
    text = written[0].read_text(encoding="utf-8")
    assert "def test_AC_1() -> None:" in text
    assert 'pytest.skip("не реализовано: AC-1")' in text
    assert "Given:" in text and "When:" in text and "Then:" in text
    assert written[0].parent == run / "tests" / "generated"


def test_incomplete_bdd_refuses_with_reason(tmp_path: Path) -> None:
    """Неполный BDD (нет Then) — отказ с причиной, а не пустой тест."""
    fr = (
        "| ID | Требование | Источник | Приоритет | Критерий приёмки (BDD) |\n"
        "|---|---|---|---|---|\n"
        "| FR-1 | x | BR-1 | P0 | AC-1. Given пользователь вошёл, When создаёт |\n"
    )
    run = _run(tmp_path, fr=fr)
    with pytest.raises(IncompleteCriterionError) as exc:
        generate(run)
    message = str(exc.value)
    assert "AC-1" in message and "Then" in message


def test_render_skeleton_names_test_by_id() -> None:
    """Имя теста выводится из id критерия."""
    criterion = parse_criteria(FR_WITH_BDD)[0]
    text = render_skeleton(criterion)
    assert f"def {ac_test_id('AC-1')}() -> None:" in text


def test_fill_test_ids_adds_column_and_links() -> None:
    """Матрица трассировки ссылается на test_id (колонка добавляется)."""
    filled = fill_test_ids(MATRIX_LEGACY)
    assert "test_id" in filled
    assert "tests/generated/test_AC_1.py::test_AC_1" in filled


def test_generate_fills_matrix_test_id(tmp_path: Path) -> None:
    """Генератор заполняет test_id в матрице прогона."""
    run = _run(tmp_path, matrix=MATRIX_LEGACY)
    generate(run)
    text = (run / "traceability-matrix.md").read_text(encoding="utf-8")
    assert "tests/generated/test_AC_1.py::test_AC_1" in text


def test_check_run_reports_implemented_without_test_id(tmp_path: Path) -> None:
    """Статус implemented без test_id — проблема check_run."""
    run = _run(tmp_path, matrix=MATRIX_WITH_TEST_ID.format(test_id=""))
    problems = " | ".join(check_run(run))
    assert "без test_id" in problems


def test_check_run_accepts_implemented_with_test_id(tmp_path: Path) -> None:
    """Статус implemented с заполненным test_id — проблемы нет."""
    matrix = MATRIX_WITH_TEST_ID.format(test_id="tests/generated/test_AC_1.py::test_AC_1")
    run = _run(tmp_path, matrix=matrix)
    problems = " | ".join(check_run(run))
    assert "без test_id" not in problems


def test_legacy_matrix_without_test_id_column_is_accepted(tmp_path: Path) -> None:
    """Старый формат матрицы (без test_id) принимается: проверка условна."""
    run = _run(tmp_path, matrix=MATRIX_LEGACY)
    problems = " | ".join(check_run(run))
    assert "test_id" not in problems
