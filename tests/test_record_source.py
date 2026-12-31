"""Запись источника в append-only манифест (PFA-0.2).

Зачем. Источник без происхождения — не основание. Здесь фиксируется, что
`record_source.py`:

- пишет запись манифеста со всеми полями контракта (`source_id`, `file`,
  `url`, `retrieved`, `kind`, `license`, `sha256`, `status`, `added_by`);
- дописывает строку и не меняет прошлые (append-only; повторный файл — новая
  строка с новым `S-NNN`);
- не перезаписывает занятый `source_id` и существующий `raw/<id>`;
- для `--url` уважает `robots.txt` (`urllib.robotparser`): запрещённая
  страница не скачивается и не сохраняется;
- внешний источник получает статус не выше «требует проверки».

Тесты без сети: парсер robots и скачиватель подменяются.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from idea_to_spec.source_manifest import (
    DEFAULT_STATUS,
    SourceError,
    effective_status,
    next_source_id,
    read_manifest,
    record_file,
    record_url,
    sha256_bytes,
)
from record_source import main

MANIFEST_FIELDS = (
    "source_id",
    "file",
    "url",
    "retrieved",
    "kind",
    "license",
    "sha256",
    "status",
    "added_by",
)


class _Robots:
    """Подменённый `robots.txt`: разрешает или запрещает всё."""

    def __init__(self, allow: bool) -> None:
        self.allow = allow

    def can_fetch(self, useragent: str, url: str) -> bool:
        return self.allow


def _run_dir(tmp_path: Path) -> Path:
    """Каталог прогона с `sources/raw/` и пустым манифестом (как scaffold)."""
    run = tmp_path / "run"
    (run / "sources" / "raw").mkdir(parents=True)
    (run / "sources" / "manifest.jsonl").write_text("", encoding="utf-8")
    return run


def _manifest(run: Path) -> list[dict[str, object]]:
    return read_manifest(run / "sources" / "manifest.jsonl")


def test_record_file_writes_all_fields_and_copies_source(tmp_path: Path) -> None:
    """Запись содержит все поля контракта; файл скопирован в `raw/S-001.*`."""
    run = _run_dir(tmp_path)
    src = tmp_path / "brief.pdf"
    src.write_bytes(b"%PDF-1.4 data")

    entry = record_file(
        run,
        src,
        kind="отчёт",
        license_="CC-BY-4.0",
        added_by="business-analyst",
        retrieved="2026-12-31",
    )

    for field in MANIFEST_FIELDS:
        assert field in entry, f"нет поля манифеста `{field}`"
    assert entry["source_id"] == "S-001"
    assert entry["file"] == "raw/S-001.pdf"
    assert entry["url"] == ""
    assert entry["retrieved"] == "2026-12-31"
    assert entry["sha256"] == sha256_bytes(b"%PDF-1.4 data")
    assert entry["status"] == DEFAULT_STATUS
    assert (run / "sources" / "raw" / "S-001.pdf").read_bytes() == b"%PDF-1.4 data"
    assert _manifest(run) == [entry]


def test_rerecord_same_file_appends_and_keeps_history(tmp_path: Path) -> None:
    """Повторный файл — новая строка с новым id; прошлые строки не меняются."""
    run = _run_dir(tmp_path)
    src = tmp_path / "report.md"
    src.write_text("# Отчёт\n", encoding="utf-8")

    first = record_file(run, src, retrieved="2026-12-31")
    manifest = run / "sources" / "manifest.jsonl"
    before = manifest.read_text(encoding="utf-8")
    second = record_file(run, src, retrieved="2026-12-31")
    after = manifest.read_text(encoding="utf-8")

    assert first["source_id"] == "S-001"
    assert second["source_id"] == "S-002"
    assert after.startswith(before), "прошлые строки манифеста изменены (не append-only)"
    assert len(_manifest(run)) == 2


def test_missing_file_is_error_without_manifest_line(tmp_path: Path) -> None:
    """Отсутствующий файл — ошибка с текстом, манифест не тронут."""
    run = _run_dir(tmp_path)
    with pytest.raises(SourceError, match="не найден"):
        record_file(run, tmp_path / "nope.md")
    assert _manifest(run) == []


def test_occupied_source_id_is_not_overwritten(tmp_path: Path) -> None:
    """Явный занятый `source_id` — ошибка, новая строка не добавляется."""
    run = _run_dir(tmp_path)
    src = tmp_path / "a.md"
    src.write_text("x", encoding="utf-8")
    record_file(run, src, source_id="S-007", retrieved="2026-12-31")

    with pytest.raises(SourceError, match="занят"):
        record_file(run, src, source_id="S-007", retrieved="2026-12-31")
    assert len(_manifest(run)) == 1


def test_existing_raw_file_is_not_overwritten(tmp_path: Path) -> None:
    """Существующий `raw/<id>` не перезаписывается (даже без строки манифеста)."""
    run = _run_dir(tmp_path)
    raw = run / "sources" / "raw" / "S-003.md"
    raw.write_text("старый файл", encoding="utf-8")
    src = tmp_path / "b.md"
    src.write_text("новый", encoding="utf-8")

    with pytest.raises(SourceError, match="не перезаписываю"):
        record_file(run, src, source_id="S-003", retrieved="2026-12-31")
    assert raw.read_text(encoding="utf-8") == "старый файл"
    assert _manifest(run) == []


def test_next_source_id_skips_manifest_and_raw(tmp_path: Path) -> None:
    """Следующий id пропускает и записи манифеста, и сиротские файлы `raw/`."""
    entries = [{"source_id": "S-001"}, {"source_id": "S-002"}]
    assert next_source_id(entries, ["S-003.md"]) == "S-004"


def test_external_source_status_ceiling() -> None:
    """Внешний источник не бывает подтверждённым; файл — может."""
    assert effective_status("подтверждено", "") == "подтверждено"
    assert effective_status("подтверждено", "https://example.com") == "требует проверки"
    assert effective_status("не прочитано", "https://example.com") == "не прочитано"


def test_record_url_forbidden_by_robots_saves_nothing(tmp_path: Path) -> None:
    """`robots.txt` запрещает — страница не скачивается и не сохраняется."""
    run = _run_dir(tmp_path)
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        return b"data"

    with pytest.raises(SourceError, match="robots"):
        record_url(
            run,
            "https://example.com/private",
            robot_parser=_Robots(allow=False),
            fetch=fetch,
        )
    assert fetched == [], "запрещённую страницу не надо скачивать"
    assert _manifest(run) == []
    assert list((run / "sources" / "raw").iterdir()) == []


def test_record_url_allowed_saves_page_and_clamps_status(tmp_path: Path) -> None:
    """Разрешённая страница сохранена в `raw/<id>.md`; статус понижен."""
    run = _run_dir(tmp_path)
    entry = record_url(
        run,
        "https://example.com/report",
        status="подтверждено",
        added_by="analyst",
        retrieved="2026-12-31",
        robot_parser=_Robots(allow=True),
        fetch=lambda url: b"<html>ok</html>",
    )

    assert entry["source_id"] == "S-001"
    assert entry["file"] == "raw/S-001.md"
    assert entry["url"] == "https://example.com/report"
    assert entry["status"] == "требует проверки", "внешний источник не бывает подтверждён"
    saved = run / "sources" / "raw" / "S-001.md"
    assert saved.read_bytes() == b"<html>ok</html>"
    assert entry["sha256"] == sha256_bytes(b"<html>ok</html>")


def test_cli_records_file_and_reports_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI пишет запись (код 0) и печатает причину ошибки (код 1)."""
    run = _run_dir(tmp_path)
    src = tmp_path / "doc.md"
    src.write_text("# doc", encoding="utf-8")

    code = main([str(run), "--file", str(src), "--added-by", "ba", "--retrieved", "2026-12-31"])
    assert code == 0
    assert "S-001" in capsys.readouterr().out
    lines = (run / "sources" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["added_by"] == "ba", "строка манифеста — валидный JSON"

    code = main([str(run), "--file", str(tmp_path / "missing.md")])
    assert code == 1
    assert "не найден" in capsys.readouterr().err


def test_cli_rejects_both_file_and_url(tmp_path: Path) -> None:
    """`--file` и `--url` взаимоисключающие (ошибка разбора аргументов)."""
    with pytest.raises(SystemExit):
        main([str(_run_dir(tmp_path)), "--file", "a.md", "--url", "https://example.com"])
