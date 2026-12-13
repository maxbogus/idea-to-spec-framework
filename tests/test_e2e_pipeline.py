"""Сквозной тест пайплайна: ответы ролей → прогон → экспорт.

Зачем. До сборщика артефактов связь «роль ответила → файл прогона заполнен»
была только ручной, и ничто не проверяло, что прогон получается
согласованным. Здесь проверяется весь путь целиком, без модели:

- каркас разворачивается во временный каталог (`OUT_ROOT` уважается);
- ответы ролей (мок-провайдер) превращаются в артефакты;
- `check_run` не находит ни одной проблемы;
- экспорт в бэклог TaskHub даёт ожидаемые счётчики;
- повторный экспорт даёт тот же результат (детерминизм).

Прогон не обращается к сети и к модели: он зелёный в CI.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec.artifact_writer import write_run

#: Корень репозитория.
REPO_ROOT = Path(__file__).resolve().parent.parent


def _mock_answers() -> dict[str, Any]:
    """Ответы ролей из мок-провайдера.

    Returns:
        Отображение «роль → разобранный ответ».
    """

    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from mock_provider import (
        _architect,
        _ba,
        _designer,
        _pm,
        _project_manager,
        _sa,
    )

    return {
        "product-manager": json.loads(_pm()),
        "business-analyst": json.loads(_ba()),
        "system-analyst": json.loads(_sa()),
        "architect": json.loads(_architect()),
        "designer": json.loads(_designer()),
        "project-manager": json.loads(_project_manager()),
    }


def _scaffold(run_dir: Path) -> None:
    """Развернуть каркас прогона во временный каталог.

    Args:
        run_dir: Каталог прогона.
    """

    result = subprocess.run(
        [
            "bash",
            str(REPO_ROOT / "scripts" / "scaffold-run.sh"),
            run_dir.name,
            "base",
            "",
            str(run_dir.parent),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"scaffold не отработал: {result.stderr}"


@pytest.fixture
def pipeline_run(tmp_path: Path) -> Path:
    """Прогон, собранный из ответов ролей.

    Args:
        tmp_path: Временный каталог pytest.

    Returns:
        Каталог прогона.
    """

    run_dir = tmp_path / "e2e-001"
    _scaffold(run_dir)
    write_run(run_dir, _mock_answers())
    return run_dir


def test_scaffold_creates_run_skeleton(pipeline_run: Path) -> None:
    """Каркас развёрнут: артефакты на месте, `sources/` создана."""
    assert (pipeline_run / "personas.md").is_file()
    assert (pipeline_run / "sources" / "manifest.jsonl").is_file()
    assert (pipeline_run / "diagrams" / "use-case.mmd").is_file()


def test_written_artifacts_replace_template_placeholders(pipeline_run: Path) -> None:
    """Артефакты заполнены данными, а не остались шаблонными."""
    personas = (pipeline_run / "personas.md").read_text(encoding="utf-8")
    assert "P-1 «Студент»" in personas
    assert "|  |  |  |  |  | да / нет |" not in personas


def test_run_is_structurally_consistent(pipeline_run: Path) -> None:
    """`check_run` не находит ни одной проблемы в собранном прогоне."""
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from check_run import check_run

    assert check_run(pipeline_run) == []


def test_export_produces_expected_counts(pipeline_run: Path, tmp_path: Path) -> None:
    """Экспорт в бэклог TaskHub даёт требования, задачи и контейнеры."""
    sys.path.insert(0, str(REPO_ROOT))
    from itsf_taskhub import export_taskhub

    report = export_taskhub(pipeline_run, dest=tmp_path / "dest", run_id="e2e-001")

    assert report.requirements == 5, "ожидались BR-1, FR-1, NFR-1, NFR-2 и UC-1"
    assert report.tasks == 1
    assert report.containers == 2


def test_export_is_deterministic(pipeline_run: Path, tmp_path: Path) -> None:
    """Повторный экспорт даёт тот же результат — детерминизм проверяем."""
    sys.path.insert(0, str(REPO_ROOT))
    from itsf_taskhub import export_taskhub

    first = export_taskhub(pipeline_run, dest=tmp_path / "one", run_id="e2e-001")
    second = export_taskhub(pipeline_run, dest=tmp_path / "two", run_id="e2e-001")

    assert first.requirements == second.requirements
    assert first.tasks == second.tasks
    assert first.containers == second.containers
    assert sorted(p.name for p in (tmp_path / "one").iterdir()) == sorted(
        p.name for p in (tmp_path / "two").iterdir()
    )


def test_scaffold_does_not_overwrite_written_artifacts(pipeline_run: Path) -> None:
    """Повторный scaffold не затирает заполненный артефакт."""
    before = (pipeline_run / "personas.md").read_bytes()
    _scaffold(pipeline_run)

    assert (pipeline_run / "personas.md").read_bytes() == before
