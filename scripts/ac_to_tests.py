"""Мост AC → тесты: скелет pytest из BDD-критериев приёмки (QUAL-0.1).

Зачем. Формат `bdd` (Given / When / Then) уже пишется в
`functional-requirements.md`, но критерий приёмки не связан с тестом: матрица
трассировки не знает `test_id`, а статус `implemented` держится на слове роли.
Это место, где спецификация становится исполняемой без новой модели — за счёт
формы, которая уже производится.

Что делает:
- читает `acceptance_criteria` (колонка «Критерий приёмки (BDD)» в
  `functional-requirements.md`) и пишет скелеты
  `tests/generated/test_<AC-id>.py`: docstring из given/when/then и тело
  `pytest.skip("не реализовано: <AC-id>")`;
- заполняет колонку `test_id` в `traceability-matrix.md`, связывая требование
  с тестом;
- неполный BDD (нет given/when/then) — отказ с причиной, а не пустой тест.

Границы: генерируется скелет, не реализация; один AC — один файл.

Запуск: `python3 scripts/ac_to_tests.py output/<run-id> [--out DIR]`.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

#: Корень репозитория: `check_run` лежит рядом со `scripts/`, а не в пакете.
_REPO_DIR = str(Path(__file__).resolve().parent.parent)
if _REPO_DIR not in sys.path:
    sys.path.insert(0, _REPO_DIR)

from check_run import (  # noqa: E402
    _BDD_HEADERS,
    AC_RE,
    BDD_MARKERS,
    _column_index,
    _find_header,
    _normalize_header,
    _rows,
)

#: Имя файла с функциональными требованиями — источник `acceptance_criteria`.
FR = "functional-requirements.md"
#: Имя матрицы трассировки — место для `test_id`.
MATRIX = "traceability-matrix.md"
#: Подкаталог сгенерированных тестов относительно прогона.
GENERATED_DIR = Path("tests") / "generated"
#: Заголовки колонки `test_id` (нормализуются `_normalize_header`).
_TEST_ID_HEADERS = frozenset({"test_id", "test-id", "testid", "тестid", "тестид"})
#: Заголовки колонки «Тест / компонент» — якорь для вставки `test_id`.
_TEST_COMPONENT_HEADERS = frozenset({"тест/компонент", "test/component", "тест", "test"})
#: Маркеры BDD в порядке следования в критерии.
_GIVEN, _WHEN, _THEN = BDD_MARKERS


@dataclass(frozen=True)
class AcceptanceCriterion:
    """Один BDD-критерий приёмки, разобранный на три части."""

    ac_id: str
    given: str
    when: str
    then: str


class IncompleteCriterionError(ValueError):
    """BDD-критерий неполный: отсутствует часть given/when/then."""


def test_id(ac_id: str) -> str:
    """Идентификатор теста по id критерия: `AC-1` → `test_AC_1`.

    Args:
        ac_id: Идентификатор критерия приёмки.

    Returns:
        Валидное имя функции pytest.
    """
    return "test_" + re.sub(r"\W", "_", ac_id)


def node_id(ac_id: str) -> str:
    """Идентификатор узла pytest для `test_id` в матрице.

    Args:
        ac_id: Идентификатор критерия приёмки.

    Returns:
        Строка вида `tests/generated/test_AC_1.py::test_AC_1`.
    """
    name = test_id(ac_id)
    return f"tests/generated/{name}.py::{name}"


def _split_cells(cell: str) -> list[tuple[str, str]]:
    """Разбить ячейку BDD на блоки `(AC-id, текст)` по вхождениям `AC-*`."""
    matches = list(AC_RE.finditer(cell))
    blocks: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(cell)
        body = cell[match.end() : end].lstrip(" .:—-\t\n")
        blocks.append((match.group(0), body.strip()))
    return blocks


def _parse_parts(ac_id: str, body: str) -> AcceptanceCriterion:
    """Выделить given/when/then из текста критерия.

    Args:
        ac_id: Идентификатор критерия.
        body: Текст критерия после `AC-N`.

    Returns:
        Разобранный критерий.

    Raises:
        IncompleteCriterionError: Если не хватает части или нарушен порядок маркеров.
    """
    positions: dict[str, int] = {}
    missing: list[str] = []
    for marker in BDD_MARKERS:
        pos = body.find(marker)
        if pos == -1:
            missing.append(marker)
        else:
            positions[marker] = pos
    if missing:
        raise IncompleteCriterionError(f"{ac_id}: неполный BDD-критерий — нет {', '.join(missing)}")
    if not (positions[_GIVEN] < positions[_WHEN] < positions[_THEN]):
        raise IncompleteCriterionError(
            f"{ac_id}: неполный BDD-критерий — нарушен порядок Given → When → Then"
        )
    given = body[positions[_GIVEN] + len(_GIVEN) : positions[_WHEN]].strip(" ,;\n\t")
    when = body[positions[_WHEN] + len(_WHEN) : positions[_THEN]].strip(" ,;\n\t")
    then = body[positions[_THEN] + len(_THEN) :].strip(" ,;\n\t")
    if not (given and when and then):
        raise IncompleteCriterionError(
            f"{ac_id}: неполный BDD-критерий — пустая часть given/when/then"
        )
    return AcceptanceCriterion(ac_id=ac_id, given=given, when=when, then=then)


def parse_criteria(fr_text: str) -> list[AcceptanceCriterion]:
    """Собрать BDD-критерии приёмки из `functional-requirements.md`.

    Args:
        fr_text: Текст файла функциональных требований.

    Returns:
        Критерии в порядке появления; пустой список, если BDD-колонки нет.

    Raises:
        IncompleteCriterionError: Если у критерия не хватает given/when/then.
    """
    rows = _rows(fr_text)
    header = _find_header(rows)
    if header is None:
        return []
    bdd_at = _column_index(header, _BDD_HEADERS)
    if bdd_at is None:
        return []
    criteria: dict[str, AcceptanceCriterion] = {}
    for cells in rows:
        if not cells or cells is header or bdd_at >= len(cells):
            continue
        for ac_id, body in _split_cells(cells[bdd_at]):
            if ac_id in criteria:
                continue
            criteria[ac_id] = _parse_parts(ac_id, body)
    return list(criteria.values())


def _doc_safe(text: str) -> str:
    """Экранировать текст для docstring в тройных кавычках."""
    return text.replace("\\", "\\\\").replace('"""', '\\"\\"\\"').replace("\n", " ")


def render_skeleton(criterion: AcceptanceCriterion) -> str:
    """Сгенерировать исходник скелета pytest для одного AC.

    Args:
        criterion: Разобранный BDD-критерий.

    Returns:
        Текст python-файла: docstring из given/when/then, тело `pytest.skip`.
    """
    node = test_id(criterion.ac_id)
    given = _doc_safe(criterion.given)
    when = _doc_safe(criterion.when)
    then = _doc_safe(criterion.then)
    return (
        f'"""AC {criterion.ac_id}: скелет теста (QUAL-0.1).\n'
        "\n"
        f"Given: {given}\n"
        f"When: {when}\n"
        f"Then: {then}\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "import pytest\n"
        "\n"
        "\n"
        f"def {node}() -> None:\n"
        f'    """AC {criterion.ac_id}.\n'
        "\n"
        f"    Given: {given}\n"
        f"    When: {when}\n"
        f"    Then: {then}\n"
        '    """\n'
        f'    pytest.skip("не реализовано: {criterion.ac_id}")\n'
    )


def _split_line(line: str) -> list[str]:
    """Разобрать строку markdown-таблицы в список ячеек."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _join_line(cells: list[str]) -> str:
    """Собрать строку markdown-таблицы из ячеек."""
    return "| " + " | ".join(cells) + " |"


def fill_test_ids(matrix_text: str) -> str:
    """Проставить колонку `test_id` в матрице трассировки по `AC-*`.

    Колонка `test_id` добавляется после «Тест / компонент», если её нет. Для
    каждой строки матрицы `AC-*` из её ячеек связываются с узлом pytest
    `tests/generated/test_AC_<n>.py::test_AC_<n>`.

    Args:
        matrix_text: Текст `traceability-matrix.md`.

    Returns:
        Текст матрицы с заполненной колонкой `test_id` (или исходный текст,
        если таблицы трассировки не найдено).
    """
    if not matrix_text.strip():
        return matrix_text
    lines = matrix_text.splitlines()
    header_index: int | None = None
    for index, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        normalized = [_normalize_header(cell) for cell in _split_line(line)]
        if "требование" in normalized or "requirement" in normalized:
            header_index = index
            break
    if header_index is None:
        return matrix_text

    block_end = header_index + 1
    while block_end < len(lines) and lines[block_end].lstrip().startswith("|"):
        block_end += 1
    separator = {i for i in range(header_index, block_end) if "---" in lines[i]}

    header_cells = _split_line(lines[header_index])
    test_at = _column_index(header_cells, _TEST_ID_HEADERS)
    if test_at is None:
        anchor = _column_index(header_cells, _TEST_COMPONENT_HEADERS)
        insert_at = (anchor + 1) if anchor is not None else len(header_cells)
        width = len(header_cells)
        for line_index in range(header_index, block_end):
            cells = _split_line(lines[line_index])
            while len(cells) < width:
                cells.append("")
            if line_index == header_index:
                value = "test_id"
            elif line_index in separator:
                value = "---"
            else:
                value = ""
            cells.insert(insert_at, value)
            lines[line_index] = _join_line(cells)
        test_at = insert_at

    for line_index in range(header_index, block_end):
        if line_index == header_index or line_index in separator:
            continue
        cells = _split_line(lines[line_index])
        ac_ids = list(dict.fromkeys(AC_RE.findall(" | ".join(cells))))
        if not ac_ids:
            continue
        while len(cells) <= test_at:
            cells.append("")
        cells[test_at] = ", ".join(dict.fromkeys(node_id(ac_id) for ac_id in ac_ids))
        lines[line_index] = _join_line(cells)

    result = "\n".join(lines)
    if matrix_text.endswith("\n"):
        result += "\n"
    return result


def generate(run_dir: Path, out_dir: Path | None = None) -> list[Path]:
    """Сгенерировать скелеты тестов и проставить `test_id` в матрице.

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        out_dir: Куда писать тесты; по умолчанию `<run>/tests/generated`.

    Returns:
        Пути созданных файлов.

    Raises:
        FileNotFoundError: Нет `functional-requirements.md`.
        IncompleteCriterionError: Неполный BDD-критерий.
    """
    fr_path = run_dir / FR
    if not fr_path.is_file():
        raise FileNotFoundError(f"нет файла: {fr_path}")
    criteria = parse_criteria(fr_path.read_text(encoding="utf-8"))
    target = out_dir if out_dir is not None else run_dir / GENERATED_DIR
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for criterion in criteria:
        path = target / f"{test_id(criterion.ac_id)}.py"
        path.write_text(render_skeleton(criterion), encoding="utf-8")
        written.append(path)
    matrix = run_dir / MATRIX
    if matrix.is_file():
        text = matrix.read_text(encoding="utf-8")
        filled = fill_test_ids(text)
        if filled != text:
            matrix.write_text(filled, encoding="utf-8")
    return written


def main(argv: list[str]) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (путь к прогону, опционально --out).

    Returns:
        0 — успех; 1 — отказ (неполный BDD / нет файла); 2 — неверные аргументы.
    """
    parser = argparse.ArgumentParser(description="AC → скелеты pytest (QUAL-0.1)")
    parser.add_argument("run_dir", nargs="?", help="Каталог прогона output/<run-id>")
    parser.add_argument("--out", help="Каталог для сгенерированных тестов")
    args = parser.parse_args(argv[1:])
    if not args.run_dir:
        parser.print_usage(sys.stderr)
        return 2
    run_dir = Path(args.run_dir)
    try:
        written = generate(run_dir, Path(args.out) if args.out else None)
    except (FileNotFoundError, IncompleteCriterionError) as exc:
        print(f"ac-to-tests: FAILED — {exc}", file=sys.stderr)
        return 1
    if not written:
        print(f"ac-to-tests: OK ({run_dir}) — BDD-критериев не найдено")
        return 0
    print(f"ac-to-tests: OK ({run_dir}) — {len(written)} скелет(ов):")
    for path in written:
        print(f"  - {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
