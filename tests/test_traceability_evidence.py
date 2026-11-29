"""Доказательство покрытия (P7): `implemented` без ссылки на коммит/тест — дефект.

Зачем. Шаблон матрицы объявляет колонку «Коммит / тест», но до P7 её содержание
ничем не проверялось: статус поднимался до `implemented`, ячейка оставалась
пустой или с прочерком, и `make check-run` считал прогон согласованным. В
реальном прогоне (jobpilot, ноябрь 2026) так жили 22 требования: код был, но
связь «требование → коммит → тест» в матрице отсутствовала, и восстановить её
можно было только руками.

Проверка условна по формату, как lifecycle (P1) и задачи (P4): матрица без
колонки «Коммит / тест» или без колонки статуса принимается — иначе
`make check-runs` упал бы на уже записанных прогонах.

Разделение ответственности: этот гейт не ходит в git. Существование коммита и
файла теста проверяет `scripts/check_links.py` (`make check-links REPO=<path>`),
которому нужен репозиторий проекта.
"""

from __future__ import annotations

from pathlib import Path

from check_run import check_run
from idea_to_spec.paths import REPO_ROOT

#: FR-таблица без lifecycle-колонок: проверки FR-таблицы не подключаются.
FR_TABLE = (
    "| ID | Требование | Источник | Приоритет | Критерий приёмки |\n"
    "|---|---|---|---|---|\n"
    "| FR-1 | x | BR-1 | P0 | AC-1 |\n"
)
#: Два FR — проверяется отчёт по каждому требованию в одной строке.
FR_TABLE_TWO = FR_TABLE + "| FR-2 | y | BR-1 | P1 | AC-2 |\n"
BR_TABLE = "| ID | Требование | Источник |\n|---|---|---|\n| BR-1 | x | src |\n"

#: Новый формат матрицы: задача, коммит/тест, статус.
NEW_HEADER = (
    "| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент "
    "| Задача (T-*) | Коммит / тест | Статус |\n"
    "|---|---|---|---|---|---|---|---|\n"
)
#: Матрица с колонкой доказательства, но без статуса — проверять нечего.
EVIDENCE_WITHOUT_STATUS_HEADER = "| Бизнес-цель | Требование | Коммит / тест |\n|---|---|---|\n"
#: Старый формат матрицы — без задачи, коммита и статуса.
LEGACY_HEADER = (
    "| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент |\n"
    "|---|---|---|---|---|\n"
)

#: Шаблон матрицы — владелец формата колонки доказательства.
TEMPLATE_FILE = REPO_ROOT / "templates" / "traceability-matrix.md"


def _row(status: str, evidence: str = "") -> str:
    """Строка матрицы нового формата с заданным статусом и доказательством."""
    return f"| G-1 | BR-1 | FR-1 | AC-1 | test | T-1 | {evidence} | {status} |\n"


def _run(tmp_path: Path, trac: str, fr_table: str = FR_TABLE) -> Path:
    """Создать минимальный прогон с FR-таблицей, BR и матрицей трассировки."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "functional-requirements.md").write_text(fr_table, encoding="utf-8")
    (run / "business-requirements.md").write_text(BR_TABLE, encoding="utf-8")
    (run / "traceability-matrix.md").write_text(trac, encoding="utf-8")
    return run


def _problems(run: Path) -> str:
    """Текст всех проблем прогона одной строкой (для assertions)."""
    return " | ".join(check_run(run))


def test_implemented_with_commit_and_test_is_accepted(tmp_path: Path) -> None:
    """`implemented` со ссылкой на коммит и тест — доказательство есть."""
    run = _run(tmp_path, NEW_HEADER + _row("implemented", "`abc1234` · `tests/test_x.py`"))

    assert "не подтверждено" not in _problems(run)


def test_implemented_without_evidence_is_reported(tmp_path: Path) -> None:
    """`implemented` с пустой ячейкой — покрытие не подтверждено."""
    run = _run(tmp_path, NEW_HEADER + _row("implemented"))
    problems = _problems(run)

    assert "FR-1" in problems and "не подтверждено" in problems


def test_implemented_with_dash_is_reported(tmp_path: Path) -> None:
    """Прочерк в ячейке доказательства — то же отсутствие доказательства."""
    run = _run(tmp_path, NEW_HEADER + _row("implemented", "—"))
    problems = _problems(run)

    assert "FR-1" in problems and "не подтверждено" in problems


def test_verified_without_evidence_is_reported(tmp_path: Path) -> None:
    """`verified` — более сильный статус, чем `implemented`: ссылка обязательна."""
    run = _run(tmp_path, NEW_HEADER + _row("verified", "—"))
    problems = _problems(run)

    assert "FR-1" in problems and "verified" in problems and "не подтверждено" in problems


def test_draft_without_evidence_is_accepted(tmp_path: Path) -> None:
    """На этапе плана доказательства ещё нет — `draft` с прочерком нормален."""
    run = _run(tmp_path, NEW_HEADER + _row("draft", "—"))

    assert "не подтверждено" not in _problems(run)


def test_draft_with_evidence_is_accepted(tmp_path: Path) -> None:
    """Тест мог быть написан раньше реализации: `draft` со ссылкой не дефект."""
    run = _run(tmp_path, NEW_HEADER + _row("draft", "`tests/test_x.py`"))

    assert "не подтверждено" not in _problems(run)


def test_legacy_matrix_without_evidence_column_is_accepted(tmp_path: Path) -> None:
    """Старый формат матрицы (без коммита и статуса) принимается."""
    run = _run(tmp_path, LEGACY_HEADER + "| G-1 | BR-1 | FR-1 | AC-1 | test |\n")

    assert "не подтверждено" not in _problems(run)


def test_evidence_column_without_status_column_is_accepted(tmp_path: Path) -> None:
    """Без колонки статуса проверять нечего: правило условно по формату."""
    run = _run(tmp_path, EVIDENCE_WITHOUT_STATUS_HEADER + "| G-1 | FR-1 |  |\n")

    assert "не подтверждено" not in _problems(run)


def test_row_with_two_requirements_reports_each_one(tmp_path: Path) -> None:
    """Строка с двумя FR без доказательства — два сообщения, не одно."""
    run = _run(
        tmp_path,
        NEW_HEADER
        + "| G-1 | BR-1 / FR-1 | §3 | AC-1 | test | T-1 |  | implemented |\n"
        + "| G-1 | BR-1 / FR-2 | §3 | AC-2 | test | T-2 |  | implemented |\n",
        fr_table=FR_TABLE_TWO,
    )
    problems = _problems(run)

    assert "FR-1" in problems and "FR-2" in problems
    assert problems.count("не подтверждено") == 2


def test_template_documents_evidence_requirement() -> None:
    """Шаблон матрицы объясняет, что `implemented` требует ссылки."""
    text = TEMPLATE_FILE.read_text(encoding="utf-8")

    assert "Коммит / тест" in text
    assert "P7" in text
