"""Тест-сторож: сторонние импорты должны быть объявлены (F063).

Зачем. `dependencies = []` не описывал фактическую среду фреймворка: `import
yaml` жил в шести модулях (включая ядро — `artifact_writer`, `role_schemas`,
`gate_checklists`), а объявлен был только в dev-группе. Потребитель из PyPI
ставит пакет без dev-зависимостей и получает `ImportError` на первой же
проверке. Локально это было не видно, потому что в системном `python3` pyyaml
стоял случайно.

Тест ловит следующую такую дыру до публикации, а не после.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Каталоги, где живёт код фреймворка.
CODE_DIRS = ("scripts", "tests")

#: Имя импорта → имя распределения, если они не совпадают (PEP 503).
#: `yaml` — самый известный случай: пакет называется `pyyaml`.
IMPORT_TO_DISTRIBUTION = {"yaml": "pyyaml"}


def _normalize(name: str) -> str:
    """Привести имя распределения к сравнимому виду (PEP 503)."""

    return re.sub(r"[-_.]+", "-", name).strip().lower()


def _declared_distributions() -> tuple[set[str], set[str]]:
    """Прочитать объявленные зависимости.

    Returns:
        Пара множеств: runtime (`[project] dependencies`) и dev
        (`[dependency-groups] dev`), в нормализованном виде.
    """

    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    runtime = {
        _normalize(re.split(r"[<>=!~\[ ;]", item, maxsplit=1)[0])
        for item in data.get("project", {}).get("dependencies", [])
    }
    dev_group = data.get("dependency-groups", {}).get("dev", [])
    dev = {
        _normalize(re.split(r"[<>=!~\[ ;]", item, maxsplit=1)[0])
        for item in dev_group
        if isinstance(item, str)
    }
    return runtime, dev


def _first_party_modules() -> set[str]:
    """Собрать имена модулей, которые лежат внутри репозитория."""

    names: set[str] = set()
    for path in REPO_ROOT.glob("*.py"):
        names.add(path.stem)
    for directory in CODE_DIRS:
        for path in (REPO_ROOT / directory).glob("*.py"):
            names.add(path.stem)
        for path in (REPO_ROOT / directory).iterdir():
            if path.is_dir() and (path / "__init__.py").exists():
                names.add(path.name)
    return names


def _third_party_imports() -> dict[str, set[Path]]:
    """Собрать сторонние импорты по файлам.

    Returns:
        Отображение «имя импорта → файлы, где он встречается».
    """

    stdlib = set(sys.stdlib_module_names)
    first_party = _first_party_modules()
    files = sorted(
        list(REPO_ROOT.glob("*.py"))
        + [path for directory in CODE_DIRS for path in (REPO_ROOT / directory).rglob("*.py")]
    )
    found: dict[str, set[Path]] = {}
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            for name in names:
                if not name or name in stdlib or name in first_party:
                    continue
                found.setdefault(name, set()).add(path.relative_to(REPO_ROOT))
    return found


def _distribution(import_name: str) -> str:
    """Имя распределения для импорта."""

    return _normalize(IMPORT_TO_DISTRIBUTION.get(import_name, import_name))



def test_every_third_party_import_is_declared() -> None:
    """Каждый сторонний импорт объявлен в pyproject.toml."""

    runtime, dev = _declared_distributions()
    undeclared = {
        name: sorted(str(path) for path in paths)
        for name, paths in _third_party_imports().items()
        if _distribution(name) not in runtime | dev
    }
    assert not undeclared, (
        "сторонний импорт не объявлен в pyproject.toml: "
        + "; ".join(f"{name} ({', '.join(paths)})" for name, paths in undeclared.items())
    )


def test_runtime_code_declares_runtime_dependencies() -> None:
    """Код в `scripts/` объявляет зависимости в `[project] dependencies`.

    Dev-группа сюда не годится: гейты и сборка прогона работают у потребителя,
    который ставит пакет без dev-зависимостей.
    """

    runtime, _ = _declared_distributions()
    runtime_files = {
        path: name
        for name, paths in _third_party_imports().items()
        for path in paths
        if path.parts[0] != "tests"
    }
    missing: dict[str, list[str]] = {}
    for path, name in runtime_files.items():
        if _distribution(name) not in runtime:
            missing.setdefault(name, []).append(str(path))
    assert not missing, (
        "зависимость нужна в runtime, но не объявлена в `[project] dependencies`: "
        + "; ".join(f"{name} ({', '.join(sorted(paths))})" for name, paths in missing.items())
    )


def test_makefile_runs_checks_through_uv() -> None:
    """Гейты идут через uv: иначе объявленные зависимости не подхватятся.

    `PYTHON ?= python3` обходил uv в 15 целях, и объявленная зависимость
    оставалась мёртвой строкой (F063).
    """

    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    match = re.search(r"^PYTHON\s*\?=\s*(.+)$", text, re.MULTILINE)
    assert match, "в Makefile нет объявления PYTHON"
    assert "uv run" in match.group(1), f"PYTHON обходит uv: {match.group(1)!r}"


def test_prereq_check_tolerates_multiword_python() -> None:
    """`check-prereqs.sh` не ломается на значении `PYTHON` с пробелом."""

    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv не установлен — проверять нечего")
    script = REPO_ROOT / "scripts" / "check-prereqs.sh"
    path = f"{Path(uv).parent}{os.pathsep}{os.environ.get('PATH', '')}"
    completed = subprocess.run(
        ["bash", str(script)],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PYTHON": "uv run python", "PATH": path},
        cwd=REPO_ROOT,
        check=False,
    )
    output = completed.stdout + completed.stderr
    assert re.search(r"OK:\s+uv run python 3\.\d+", output), output
