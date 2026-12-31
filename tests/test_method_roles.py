"""Правило «роль получает только свои методы» (PFA-2.4).

Проверяется, что метод (`methods/*.md`) упомянут в промпте только у ролей,
которым он назначен в `handout-index.md`; чужой метод — дефект. Только stdlib.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from check_method_roles import check

from idea_to_spec.paths import REPO_ROOT

MODULE = REPO_ROOT / "scripts" / "check_method_roles.py"


def _repo_with_role(tmp_path: Path, methods_cell: str, prompt_body: str) -> Path:
    """Мини-репозиторий: одна роль, её промпт и строка handout-index."""
    (tmp_path / "prompts" / "roles").mkdir(parents=True)
    (tmp_path / "prompts" / "roles" / "role-x.md").write_text(prompt_body, encoding="utf-8")
    handout = (
        "# Handout\n\n"
        "| Роль | Промпт | Методы (навыки) | Скилы | Артефакты | Гейт |\n"
        "|---|---|---|---|---|---|\n"
        f"| Role X | `prompts/roles/role-x.md` | {methods_cell} | — | — | BA-gate |\n"
    )
    (tmp_path / "handout-index.md").write_text(handout, encoding="utf-8")
    return tmp_path


def test_repo_role_methods_are_consistent() -> None:
    """В текущем репозитории чужой метод в промптах не подставлен."""
    assert check(REPO_ROOT) == []


def test_own_method_is_allowed(tmp_path: Path) -> None:
    """Метод, назначенный роли в handout-index, — не дефект."""
    root = _repo_with_role(
        tmp_path,
        "`fact-hypothesis-forecast.md`",
        "Применяй `methods/fact-hypothesis-forecast.md`.\n",
    )
    assert check(root) == []


def test_foreign_method_is_reported(tmp_path: Path) -> None:
    """Метод, подставленный чужой роли, ловится."""
    root = _repo_with_role(
        tmp_path,
        "`fact-hypothesis-forecast.md`",
        "Применяй `methods/variants.md`.\n",
    )
    problems = check(root)
    assert any("variants.md" in problem and "не назначен" in problem for problem in problems)


def test_module_is_stdlib_only() -> None:
    """Внешних зависимостей нет: только stdlib (PFA-2.4)."""
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    roots.discard("__future__")
    assert roots <= set(sys.stdlib_module_names), roots - set(sys.stdlib_module_names)
