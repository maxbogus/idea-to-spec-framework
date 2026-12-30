"""BACKLOG-зеркало экспорта TaskHub (ATOM-3.2).

Зачем. `make taskhub-export --backlog-mirror` пишет в каталог экспорта
человекочитаемое зеркало `BACKLOG.md` (id/тип/приоритет/статус/заголовок).
Канон статусов — TaskHub; зеркало только для чтения и не является узлами
импорта. По умолчанию выключено — обычный экспорт не меняется.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from itsf_taskhub import export_taskhub

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "output" / "auto-001"


def _run_copy(tmp_path: Path) -> Path:
    run = tmp_path / "auto-009"
    run.mkdir()
    for name in (
        "business-requirements.md",
        "functional-requirements.md",
        "nonfunctional-requirements.md",
        "use-cases.md",
        "traceability-matrix.md",
    ):
        shutil.copy2(RUN / name, run / name)
    return run


def test_backlog_mirror_written_when_requested(tmp_path: Path) -> None:
    """С `backlog_mirror=True` пишется BACKLOG.md со сводкой узлов."""
    run = _run_copy(tmp_path)
    dest = tmp_path / "dest"
    report = export_taskhub(run, dest=dest, backlog_mirror=True)
    assert "BACKLOG.md" in report.files
    mirror = dest / "BACKLOG.md"
    assert mirror.is_file()
    text = mirror.read_text(encoding="utf-8")
    assert "# BACKLOG" in text
    assert "itsf:auto-009:FR-1" in text
    assert "| ID | Тип | Приоритет | Статус | Заголовок |" in text


def test_backlog_mirror_off_by_default(tmp_path: Path) -> None:
    """Без флага BACKLOG.md не создаётся (обратная совместимость экспорта)."""
    run = _run_copy(tmp_path)
    dest = tmp_path / "dest"
    report = export_taskhub(run, dest=dest)
    assert "BACKLOG.md" not in report.files
    assert not (dest / "BACKLOG.md").exists()
