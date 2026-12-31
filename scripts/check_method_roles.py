"""Правило «роль получает только свои методы» (PFA-2.4).

Разбирает сквозную таблицу `handout-index.md` (роль → промпт и методы) и
сверяет с ней ссылки `methods/*.md` в промптах ролей и субагентов. Метод,
подставленный чужой роли (есть в промпте, но не назначен ей в таблице), —
дефект. Только stdlib.

Запуск: `python3 scripts/check_method_roles.py` или `make check-method-roles`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

#: Корень репозитория (скрипт лежит в `scripts/`).
REPO_ROOT = Path(__file__).resolve().parent.parent

#: Источник правды: сквозная таблица роль → промпт, методы.
HANDOUT = Path("handout-index.md")

#: Ссылка на метод в промпте: `methods/<имя>.md`.
_METHOD_REF_RE = re.compile(r"methods/([a-z0-9-]+[.]md)")

#: Путь к промпту в ячейке таблицы: `prompts/...md` или `subagents/...md`.
_PROMPT_PATH_RE = re.compile(r"`((?:prompts|subagents)/[^`]+[.]md)`")

#: Имя метода в ячейке «Методы (навыки)»: `<имя>.md`.
_METHOD_NAME_RE = re.compile(r"([A-Za-z0-9_-]+[.]md)")


def _cells(line: str) -> list[str]:
    """Разбить строку markdown-таблицы на ячейки."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_separator(cells: list[str]) -> bool:
    """Строка-разделитель таблицы (`|---|:--:|`)."""
    return all(bool(cell) and set(cell) <= {"-", ":", " "} for cell in cells)


def _role_method_rows(text: str) -> list[tuple[str, list[str], bool]]:
    """Строки сквозной таблицы: (промпт, разрешённые методы, «диспетчер»).

    Args:
        text: Содержимое `handout-index.md`.

    Returns:
        Список троек. Третий элемент True — у роли «все» методы (диспетчер),
        такая строка не проверяется.
    """
    rows: list[tuple[str, list[str], bool]] = []
    prompt_idx = methods_idx = -1
    started = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if started:
                break
            continue
        cells = _cells(line)
        if not started:
            has_prompt = any(cell.startswith("Промпт") for cell in cells)
            has_methods = any(cell.startswith("Методы") for cell in cells)
            if has_prompt and has_methods:
                prompt_idx = next(i for i, c in enumerate(cells) if c.startswith("Промпт"))
                methods_idx = next(i for i, c in enumerate(cells) if c.startswith("Методы"))
                started = True
            continue
        if len(cells) <= max(prompt_idx, methods_idx) or _is_separator(cells):
            continue
        prompt_match = _PROMPT_PATH_RE.search(cells[prompt_idx])
        if not prompt_match:
            continue
        methods_cell = cells[methods_idx]
        if "все" in methods_cell.lower():
            rows.append((prompt_match.group(1), [], True))
            continue
        allowed = sorted(set(_METHOD_NAME_RE.findall(methods_cell)))
        rows.append((prompt_match.group(1), allowed, False))
    return rows


def check(root: Path) -> list[str]:
    """Найти методы, подставленные чужой роли.

    Args:
        root: Корень репозитория.

    Returns:
        Список проблем (пустой — все методы в промптах назначены своим ролям).
    """
    handout = root / HANDOUT
    if not handout.is_file():
        return [f"{HANDOUT.as_posix()}: файл не найден"]
    problems: list[str] = []
    for prompt_path, allowed, dispatcher in _role_method_rows(
        handout.read_text(encoding="utf-8")
    ):
        if dispatcher:
            continue
        prompt_file = root / prompt_path
        if not prompt_file.is_file():
            problems.append(f"{prompt_path}: промпт из handout-index не найден")
            continue
        refs = set(_METHOD_REF_RE.findall(prompt_file.read_text(encoding="utf-8")))
        for name in sorted(refs - set(allowed)):
            problems.append(
                f"{prompt_path}: метод {name} не назначен роли в handout-index.md"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию sys.argv[1:]).

    Returns:
        0 — чужих методов нет; 1 — найдены дефекты.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="корень репозитория")
    args = parser.parse_args(argv)
    problems = check(args.root)
    if problems:
        print("check-method-roles: FAILED")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("check-method-roles: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
