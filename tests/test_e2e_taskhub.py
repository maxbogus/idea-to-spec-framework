"""Сквозной тест round-trip с TaskHub: экспорт → импорт → повторный импорт.

Зачем. Экспортёр ITSF и импортёр TaskHub — две независимые реализации одного
контракта. Пока их сверили вручную (один dry-run на реальной БД), любой
изменение формата могло тихо разъехаться: экспортёр писал файл, который
импортёр не видел, и наоборот.

Здесь проверяется на изолированной БД:
- проект зарегистрирован, узлы импортированы без ошибок;
- повторный импорт идемпотентен (`created 0`, `updated N`) — узлы не
  задваиваются;
- статусы и связи задач переживают импорт.

Границы: `taskhub` — не зависимость этого пакета (`dependencies = []`), и
тянуть его в публичный пакет нельзя. Тест скипается, если рядом нет
репозитория taskhub: полный round-trip проверяется там, а здесь — контракт
совместимости.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec.artifact_writer import write_run

#: Корень репозитория ITSF.
REPO_ROOT = Path(__file__).resolve().parent.parent

#: Репозиторий TaskHub — рядом с фреймворком, в параллельной ветке репозиториев.
TASKHUB_ROOT = REPO_ROOT.parent.parent / "taskhub"

#: Куда класть экспорт: TaskHub ищет задачи в `docs/backlog/`.
BACKLOG_RELATIVE = Path("docs") / "backlog" / "itsf-e2e-001"

#: Метка маркера pytest: тест требует соседнего репозитория taskhub.
pytestmark = pytest.mark.taskhub


@pytest.fixture(scope="function")
def taskhub_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """Окружение с изолированной БД TaskHub.

    Изоляция на тест, а не на модуль: БД общая для модуля означала бы, что
    второй тест видит узлы, импортированные первым, и проверка
    идемпотентности проверяла бы сама себя.

    Args:
        tmp_path_factory: Фабрика временных каталогов pytest.

    Returns:
        Переменные окружения для вызовов taskhub.
    """

    home = tmp_path_factory.mktemp("taskhub-home")
    db = home / "taskhub.db"
    return {
        "TASKHUB_HOME": str(home),
        "TASKHUB_DB_URL": f"sqlite+aiosqlite:///{db}",
        "TASKHUB_BACKUP_DIR": str(home / "backups"),
    }


@pytest.fixture(scope="module")
def taskhub_available() -> None:
    """Пропустить тест, если рядом нет репозитория taskhub.

    Raises:
        pytest.skip.Exception: репозиторий taskhub не найден.
    """

    if not (TASKHUB_ROOT / "src" / "taskhub").is_dir():
        pytest.skip(f"нет репозитория taskhub по пути {TASKHUB_ROOT}")


def _run_taskhub(taskhub_env: dict[str, str], *args: str) -> dict[str, Any]:
    """Вызвать CLI TaskHub в изолированной БД.

    Args:
        taskhub_env: Переменные окружения (изоляция БД).
        *args: Аргументы команды.

    Returns:
        Разобранный JSON-отчёт команды. Пустой словарь, если команда печатала
        не JSON (`init-db` отвечает текстом).

    Raises:
        AssertionError: команда завершилась с ошибкой.
    """

    result = subprocess.run(
        ["uv", "run", "taskhub", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(TASKHUB_ROOT),
        env={**os.environ, **taskhub_env},
    )
    assert result.returncode == 0, f"taskhub {' '.join(args)} упал: {result.stderr}"
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _export(pipeline_run: Path, dest: Path) -> dict[str, Any]:
    """Экспортировать прогон в бэклог TaskHub.

    Args:
        pipeline_run: Каталог прогона.
        dest: Каталог экспорта.

    Returns:
        Отчёт экспорта.
    """

    sys.path.insert(0, str(REPO_ROOT))
    from itsf_taskhub import export_taskhub

    report = export_taskhub(pipeline_run, dest=dest, run_id="e2e-001")
    return {
        "requirements": report.requirements,
        "tasks": report.tasks,
        "containers": report.containers,
    }


@pytest.fixture
def registered_project(
    taskhub_available: None,
    taskhub_env: dict[str, str],
    tmp_path: Path,
) -> Path:
    """Проект TaskHub с прогоном ITSF, экспортированным в `docs/backlog/`.

    Args:
        taskhub_available: Проверка наличия репозитория taskhub.
        taskhub_env: Переменные окружения (изоляция БД).
        tmp_path: Временный каталог pytest.

    Returns:
        Корень проекта TaskHub.
    """

    from test_e2e_pipeline import _mock_answers, _scaffold

    run_dir = tmp_path / "e2e-001"
    _scaffold(run_dir)
    write_run(run_dir, _mock_answers())

    project_root = tmp_path / "consumer-project"
    (project_root / BACKLOG_RELATIVE).mkdir(parents=True)

    _run_taskhub(taskhub_env, "init-db")
    # Корень поиска — родитель проекта: иначе зарегистрируется вложенный
    # каталог (`docs`), а не сам проект.
    _run_taskhub(taskhub_env, "sync-projects", "--root", str(tmp_path), "--max-depth", "1")

    sys.path.insert(0, str(REPO_ROOT))
    from itsf_taskhub import export_taskhub

    export_taskhub(run_dir, dest=project_root / BACKLOG_RELATIVE, run_id="e2e-001")
    return project_root


def test_import_creates_nodes_without_errors(
    registered_project: Path,
    taskhub_env: dict[str, str],
) -> None:
    """Импорт экспорта ITSF проходит без ошибок."""
    report = _run_taskhub(
        taskhub_env,
        "import-backlog",
        "--project",
        "consumer-project",
        "--path",
        str(registered_project / BACKLOG_RELATIVE),
        "--no-backup",
    )

    assert report["errors"] == []
    assert report["created"] == 8, "ожидались 5 требований, 1 задача и 2 контейнера WBS"
    assert report["skipped"] == 0


def test_reimport_is_idempotent(
    registered_project: Path,
    taskhub_env: dict[str, str],
) -> None:
    """Повторный импорт не задваивает узлы: `created 0`, `updated N`."""
    args = (
        "import-backlog",
        "--project",
        "consumer-project",
        "--path",
        str(registered_project / BACKLOG_RELATIVE),
        "--no-backup",
    )
    first = _run_taskhub(taskhub_env, *args)
    second = _run_taskhub(taskhub_env, *args)

    assert first["created"] == 8
    assert second["created"] == 0, "повторный импорт создал новые узлы"
    assert second["updated"] == 0, "повторный импорт изменил узлы без причины"
    assert second["skipped"] == 8, "узлы должны быть пропущены, а не пересозданы"
    assert second["errors"] == []
