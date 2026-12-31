"""Релевантность источника задаче по доменным терминам (PFA-2.4).

Цитата из постороннего источника не подтверждает утверждение: источник должен
делиться доменными терминами с артефактами прогона (без TF-IDF и лемматизации;
термины — данные прогона, а не константа в коде).
"""

from __future__ import annotations

import json
from pathlib import Path

from idea_to_spec.source_manifest import sha256_bytes
from idea_to_spec.sources_check import check_run_sources

TASK = "Бриф: приложение для заметок, синхронизация между устройствами, поиск записей."


def _run(tmp_path: Path, source_text: str, quote: str) -> Path:
    """Прогон с одним источником S-001 и цитатой-ссылкой на него в brief.md."""
    run = tmp_path / "run"
    (run / "sources" / "raw").mkdir(parents=True)
    data = source_text.encode("utf-8")
    (run / "sources" / "raw" / "S-001.md").write_bytes(data)
    entry = {
        "source_id": "S-001",
        "file": "raw/S-001.md",
        "url": "",
        "retrieved": "2026-12-31",
        "kind": "статья",
        "license": "CC-BY-4.0",
        "sha256": sha256_bytes(data),
        "status": "требует проверки",
        "added_by": "analyst",
    }
    (run / "sources" / "manifest.jsonl").write_text(
        json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (run / "brief.md").write_text(
        f"{TASK} Цитата: «{quote}» (S-001#p1).\n", encoding="utf-8"
    )
    return run


def test_foreign_source_quote_is_not_confirmed(tmp_path: Path) -> None:
    """Посторонний источник (нет общих терминов) не подтверждает цитату."""
    source = "Огородники собирают урожай картофеля и поливают грядки каждое утро."
    quote = "Огородники собирают урожай картофеля"
    result = check_run_sources(_run(tmp_path, source, quote))
    assert result.quotes_confirmed == 0
    assert any("не относится к задаче" in problem for problem in result.problems)


def test_relevant_source_quote_is_confirmed(tmp_path: Path) -> None:
    """Источник с общими доменными терминами подтверждает дословную цитату."""
    source = "Сервис синхронизации заметок хранит записи на устройствах пользователя."
    quote = "Сервис синхронизации заметок хранит записи"
    result = check_run_sources(_run(tmp_path, source, quote))
    assert result.problems == []
    assert result.quotes_checked == 1
    assert result.quotes_confirmed == 1
