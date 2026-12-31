"""Оглавление источников `sources/index.md` из манифеста (PFA-2.3).

Зачем. Манифест читает машина, а человеку нужна таблица: какие источники
есть, что подтверждено, что «требует проверки» и где использовано. Таблица
строится из `manifest.jsonl` (последняя запись по id) и ссылок `S-*` в
артефактах; повторная сборка идемпотентна.
"""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

from sources_index import main

from idea_to_spec.source_manifest import sha256_bytes
from idea_to_spec.sources_check import render_sources_index, write_sources_index


def _entry(sid: str, filename: str, data: bytes, **overrides: object) -> dict[str, object]:
    """Корректная запись манифеста (с правильным sha256)."""
    entry: dict[str, object] = {
        "source_id": sid,
        "file": f"raw/{filename}",
        "url": "",
        "retrieved": "2026-12-31",
        "kind": "отчёт",
        "license": "CC-BY-4.0",
        "sha256": sha256_bytes(data),
        "status": "требует проверки",
        "added_by": "analyst",
    }
    entry.update(overrides)
    return entry


def _run(tmp_path: Path) -> Path:
    """Прогон с двумя источниками и ссылками на них в артефактах."""
    run = tmp_path / "run"
    (run / "sources" / "raw").mkdir(parents=True)
    first = b"# source one"
    second = b"# source two"
    (run / "sources" / "raw" / "S-001.md").write_bytes(first)
    (run / "sources" / "raw" / "S-002.md").write_bytes(second)
    entries = [
        _entry("S-001", "S-001.md", first, title="Годовой отчёт"),
        _entry("S-002", "S-002.md", second, retrieved="2026-11-01", status="не прочитано"),
    ]
    (run / "sources" / "manifest.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n",
        encoding="utf-8",
    )
    (run / "brief.md").write_text("BR-1 (S-001) — основание.\n", encoding="utf-8")
    (run / "functional-requirements.md").write_text(
        "FR-1 «цитата» (S-001#p2); FR-2 (S-002).\n", encoding="utf-8"
    )
    return run


def test_index_has_required_columns_and_rows(tmp_path: Path) -> None:
    """Таблица содержит id, название, дату, статус и где использован."""
    text = render_sources_index(_run(tmp_path))
    for header in ("ID", "Название", "Дата", "Статус", "Где использован"):
        assert header in text
    assert "| `S-001` | Годовой отчёт | 2026-12-31 | требует проверки |" in text
    assert "brief.md" in text and "functional-requirements.md" in text
    assert "`S-002`" in text
    assert "S-002.md" in text  # название-фолбэк — имя файла
    assert "не прочитано" in text


def test_index_last_entry_per_id_wins(tmp_path: Path) -> None:
    """Дубль id: действует последняя запись манифеста."""
    run = _run(tmp_path)
    line = json.dumps(
        _entry("S-001", "S-001.md", b"# source one", title="Исправленное название"),
        ensure_ascii=False,
    )
    with (run / "sources" / "manifest.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    text = render_sources_index(run)
    assert "Исправленное название" in text
    assert "Годовой отчёт" not in text


def test_index_rebuild_is_idempotent(tmp_path: Path) -> None:
    """Повторная сборка без изменений манифеста файл не меняет."""
    run = _run(tmp_path)
    path1, changed1 = write_sources_index(run)
    assert path1 is not None and changed1 is True
    first = path1.read_text(encoding="utf-8")
    path2, changed2 = write_sources_index(run)
    assert path2 == path1
    assert changed2 is False
    assert path2.read_text(encoding="utf-8") == first


def test_index_changes_when_manifest_changes(tmp_path: Path) -> None:
    """Новая запись манифеста — index пересобирается."""
    run = _run(tmp_path)
    path, _changed = write_sources_index(run)
    assert path is not None
    before = path.read_text(encoding="utf-8")
    with (run / "sources" / "manifest.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                _entry("S-001", "S-001.md", b"# source one", status="подтверждено"),
                ensure_ascii=False,
            )
            + "\n"
        )
    path2, changed = write_sources_index(run)
    assert changed is True
    assert path2 is not None and path2.read_text(encoding="utf-8") != before


def test_index_skips_without_sources(tmp_path: Path) -> None:
    """Нет `sources/` — оглавление не строится."""
    run = tmp_path / "old"
    run.mkdir()
    assert render_sources_index(run) == ""
    assert write_sources_index(run) == (None, False)


def test_cli_writes_index(tmp_path: Path) -> None:
    """CLI пишет `sources/index.md`; без каталога — код 1."""
    run = _run(tmp_path)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        assert main([str(run)]) == 0
    assert (run / "sources" / "index.md").is_file()
    assert "sources-index:" in buffer.getvalue()
    assert main([str(tmp_path / "nope")]) == 1
