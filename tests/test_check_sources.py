"""Проверка папки источников: схема, sha256, ссылки S-* (PFA-0.3).

Зачем. Манифест без проверки — просто файл. Тесты фиксируют, что
`check_sources.py` падает на дубле `source_id`, отсутствующем файле,
несовпадении `sha256`, ссылке `S-*` вне манифеста и внешнем источнике со
статусом «подтверждено»; пропускает прогон без `sources/`; перечисляет
сиротские файлы `raw/` как пропущенные.

Тесты детерминированные (без сети): манифест и файлы лежат во временном
каталоге.
"""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

from check_sources import main
from idea_to_spec.source_manifest import sha256_bytes
from idea_to_spec.sources_check import check_run_sources, review_run_sources


def _entry(
    sid: str = "S-001",
    filename: str = "S-001.md",
    data: bytes = b"# source",
    **overrides: object,
) -> dict[str, object]:
    """Собрать корректную запись манифеста (с правильным sha256)."""
    entry: dict[str, object] = {
        "source_id": sid,
        "file": f"raw/{filename}",
        "url": "",
        "retrieved": "2026-12-31",
        "kind": "документ",
        "license": "CC-BY-4.0",
        "sha256": sha256_bytes(data),
        "status": "требует проверки",
        "added_by": "analyst",
    }
    entry.update(overrides)
    return entry


def _make_run(
    tmp_path: Path,
    entries: list[dict[str, object]],
    raw: dict[str, bytes] | None = None,
    artifacts: dict[str, str] | None = None,
) -> Path:
    """Прогон с `sources/raw/`, манифестом и артефактами."""
    run = tmp_path / "run"
    (run / "sources" / "raw").mkdir(parents=True)
    if raw:
        for name, data in raw.items():
            (run / "sources" / "raw" / name).write_bytes(data)
    lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
    (run / "sources" / "manifest.jsonl").write_text(
        "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
    )
    if artifacts:
        for name, text in artifacts.items():
            (run / name).write_text(text, encoding="utf-8")
    return run


def _clean_run(tmp_path: Path) -> Path:
    """Корректный прогон: один источник и ссылка на него."""
    data = b"# Source\nbody"
    return _make_run(
        tmp_path,
        [_entry(data=data)],
        raw={"S-001.md": data},
        artifacts={"brief.md": "BR-1 (S-001#p2) — основание.\n"},
    )


def test_clean_run_has_no_problems(tmp_path: Path) -> None:
    """Корректный прогон: проблем нет, счётчики источников и ссылок верны."""
    result = check_run_sources(_clean_run(tmp_path))
    assert result.skipped is False
    assert result.problems == []
    assert result.sources == 1
    assert result.references == 1
    assert result.warnings == []


def test_duplicate_source_id_is_flagged(tmp_path: Path) -> None:
    """Дубль `source_id` — дефект (даже если обе записи корректны)."""
    data = b"# source"
    run = _make_run(
        tmp_path,
        [_entry(data=data), _entry(data=data)],
        raw={"S-001.md": data},
        artifacts={"brief.md": "S-001\n"},
    )
    result = check_run_sources(run)
    assert any("дубль source_id S-001" in problem for problem in result.problems)


def test_last_entry_for_id_wins_but_duplicate_is_flagged(tmp_path: Path) -> None:
    """Эффективная запись по id — последняя; первой (битой) в проверке нет."""
    last = b"last"
    run = _make_run(
        tmp_path,
        [
            _entry("S-001", "S-001.md", b"first"),  # файла нет
            _entry("S-001", "S-002.md", last),
        ],
        raw={"S-002.md": last},
        artifacts={"brief.md": "S-001\n"},
    )
    result = check_run_sources(run)
    assert any("дубль source_id S-001" in problem for problem in result.problems)
    assert not any("файл не найден" in problem for problem in result.problems)


def test_missing_file_is_flagged(tmp_path: Path) -> None:
    """Запись ссылается на файл, которого нет в `sources/`."""
    run = _make_run(tmp_path, [_entry(filename="missing.md")], raw={})
    result = check_run_sources(run)
    assert any("файл не найден" in problem and "missing.md" in problem for problem in result.problems)


def test_sha256_mismatch_is_flagged(tmp_path: Path) -> None:
    """Файл изменился после записи — sha256 не совпадает."""
    run = _make_run(tmp_path, [_entry(data=b"original")], raw={"S-001.md": b"changed"})
    result = check_run_sources(run)
    assert any("sha256 не совпадает" in problem for problem in result.problems)


def test_reference_outside_manifest_is_flagged(tmp_path: Path) -> None:
    """Ссылка `S-999` в артефакте, которой нет в манифесте, — дефект."""
    run = _clean_run(tmp_path)
    (run / "brief.md").write_text("см. S-999 и S-001\n", encoding="utf-8")
    result = check_run_sources(run)
    assert any("S-999" in problem and "вне манифеста" in problem for problem in result.problems)


def test_external_source_confirmed_is_flagged(tmp_path: Path) -> None:
    """Внешний источник (`url`) со статусом «подтверждено» — дефект."""
    data = b"<html>page</html>"
    run = _make_run(
        tmp_path,
        [_entry(data=data, url="https://example.com/report", status="подтверждено")],
        raw={"S-001.md": data},
    )
    result = check_run_sources(run)
    assert any("подтверждено" in problem and "S-001" in problem for problem in result.problems)


def test_external_kind_cannot_be_confirmed(tmp_path: Path) -> None:
    """Источник `kind: external` (даже без url) не может быть «подтверждено». """
    data = b"# source"
    run = _make_run(
        tmp_path,
        [_entry(data=data, kind="external", status="подтверждено")],
        raw={"S-001.md": data},
    )
    result = check_run_sources(run)
    assert any("подтверждено" in problem and "S-001" in problem for problem in result.problems)


def test_unread_source_is_reported_with_reason(tmp_path: Path) -> None:
    """Статус «не прочитано» — пропуск с причиной из `note` в предупреждениях."""
    data = b"%PDF-1.4 scanned"
    run = _make_run(
        tmp_path,
        [_entry(data=data, status="не прочитано", note="скан без текстового слоя")],
        raw={"S-001.md": data},
    )
    result = check_run_sources(run)
    assert result.problems == []
    assert any(
        "не прочитано" in warning and "скан без текстового слоя" in warning
        for warning in result.warnings
    )


def test_no_sources_folder_is_skipped(tmp_path: Path) -> None:
    """Нет `sources/` — пропуск без проблем (старые прогоны не ломаются)."""
    run = tmp_path / "old"
    run.mkdir()
    (run / "brief.md").write_text("S-001 без источников\n", encoding="utf-8")
    result = check_run_sources(run)
    assert result.skipped is True
    assert result.problems == []
    assert result.warnings == []


def test_orphan_raw_file_is_reported_as_warning(tmp_path: Path) -> None:
    """Файл `raw/` без записи в манифесте — предупреждение, не ошибка."""
    run = _clean_run(tmp_path)
    (run / "sources" / "raw" / "S-009.md").write_bytes(b"extra")
    result = check_run_sources(run)
    assert result.problems == []
    assert any("пропущен raw/S-009.md" in warning for warning in result.warnings)


def test_invalid_manifest_json_is_a_problem(tmp_path: Path) -> None:
    """Битая строка манифеста — проблема разбора, а не исключение."""
    run = _clean_run(tmp_path)
    (run / "sources" / "manifest.jsonl").write_text("{не json}\n", encoding="utf-8")
    result = check_run_sources(run)
    assert any("невалидный JSON" in problem for problem in result.problems)


def test_cli_ok_and_fail_exit_codes(tmp_path: Path) -> None:
    """CLI: 0 на корректном прогоне, 1 на дефекте."""
    run = _clean_run(tmp_path)
    assert main([str(run)]) == 0

    (run / "sources" / "raw" / "S-001.md").write_bytes(b"changed")
    assert main([str(run)]) == 1


def test_cli_skip_and_missing_dir(tmp_path: Path) -> None:
    """CLI: нет `sources/` → 0 (пропуск); нет каталога прогона → 1."""
    old = tmp_path / "old"
    old.mkdir()
    assert main([str(old)]) == 0
    assert main([str(tmp_path / "nope")]) == 1


def test_cli_json_envelope(tmp_path: Path) -> None:
    """`--json` отдаёт конверт со `schema_version` и деталями."""
    run = _clean_run(tmp_path)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        assert main([str(run), "--json"]) == 0
    payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
    assert payload["schema_version"] == "1"
    assert payload["ok"] is True
    assert payload["details"]["sources"] == 1
    assert payload["details"]["skipped"] is False


def test_review_unchanged_source_is_clean(tmp_path: Path) -> None:
    """`--review`: неизменённый файл — «не изменился», код 0."""
    run = _clean_run(tmp_path)
    reviews = review_run_sources(run)
    assert len(reviews) == 1
    assert reviews[0].source_id == "S-001"
    assert reviews[0].changed is False
    assert reviews[0].status == "не изменился"
    assert main([str(run), "--review"]) == 0


def test_review_changed_source_is_stale(tmp_path: Path) -> None:
    """`--review`: изменённый файл — «изменился», код 1."""
    run = _clean_run(tmp_path)
    (run / "sources" / "raw" / "S-001.md").write_bytes(b"changed body")
    reviews = review_run_sources(run)
    assert reviews[0].changed is True
    assert reviews[0].status == "изменился"
    assert main([str(run), "--review"]) == 1


def test_review_json_reports_stale_items(tmp_path: Path) -> None:
    """`--review --json`: ok=false и item с source_id/file/status."""
    run = _clean_run(tmp_path)
    (run / "sources" / "raw" / "S-001.md").write_bytes(b"changed")
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main([str(run), "--review", "--json"])
    payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
    assert code == 1
    assert payload["ok"] is False
    assert payload["details"]["stale"] == 1
    item = payload["details"]["items"][0]
    assert item["source_id"] == "S-001"
    assert item["file"] == "raw/S-001.md"
    assert item["status"] == "изменился"


def test_review_without_sources_is_clean(tmp_path: Path) -> None:
    """`--review` без `sources/` — пересматривать нечего, код 0."""
    run = tmp_path / "old"
    run.mkdir()
    assert review_run_sources(run) == []
    assert main([str(run), "--review"]) == 0
