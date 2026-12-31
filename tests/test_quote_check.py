"""Дословность цитаты после нормализации (PFA-0.4).

Зачем. Дословность цитаты — главный механизм честности: модель может
написать связный текст, но не может процитировать то, чего в источнике нет.
Тесты фиксируют:

- нормализацию (регистр, `ё`, кавычки, тире, пробелы/переносы) и подтверждение
  цитаты с «ёлочками» и `ё`;
- пересказ не подтверждается (`not_found`), короткая цитата — `too_short`;
- перенос строки внутри цитаты и разные тире подтверждаются;
- проверка встроена в `check_sources` (`«…» (S-NNN#pN)`).
"""

from __future__ import annotations

import json
from pathlib import Path

from idea_to_spec.quote_check import (
    MIN_QUOTE_CHARS,
    check_quote,
    normalize_text,
    paragraph_anchor,
    split_paragraphs,
)
from idea_to_spec.source_manifest import sha256_bytes
from idea_to_spec.sources_check import check_run_sources

SOURCE = (
    "Компания «Пластилин» растёт на 30% в год — несмотря на кризис\n"
    "и падение рынка в целом.\n"
    "\n"
    "Вторая страница: выручка 120 млн рублей за прошлый год.\n"
)


def test_normalize_case_yo_quotes_and_spaces() -> None:
    """Регистр, `ё`, кавычки и пробелы сводятся к одной форме."""
    normalized = normalize_text("  Компания   «Пластилин»\nРАСТЁТ  ")
    assert normalized == 'компания "пластилин" растет'


def test_normalize_dash_variants() -> None:
    """Дефис, en dash и em dash — один символ после нормализации."""
    assert normalize_text("а — б – в - г") == "а - б - в - г"


def test_quote_with_yo_and_guillemets_confirmed() -> None:
    """Цитата с `ё` и «ёлочками» подтверждается после нормализации."""
    quote = 'компания "пластилин" растет на 30% в год'
    result = check_quote(quote, SOURCE)
    assert result.status == "confirmed"
    assert result.confirmed is True


def test_paraphrase_is_not_confirmed() -> None:
    """Пересказ другими словами не подтверждается — отказ с причиной."""
    result = check_quote("Компания уверенно увеличивает прибыль каждый год", SOURCE)
    assert result.status == "not_found"
    assert "не найдена" in result.reason


def test_short_quote_is_too_short() -> None:
    """Короткая и пустая цитата — `too_short`, а не подтверждение."""
    assert check_quote("рост", SOURCE).status == "too_short"
    assert check_quote("", SOURCE).status == "too_short"


def test_min_quote_chars_boundary() -> None:
    """`MIN_QUOTE_CHARS` — граница: на символ короче — `too_short`."""
    short = "a" * (MIN_QUOTE_CHARS - 1)
    exact = "a" * MIN_QUOTE_CHARS
    assert check_quote(short, f"x {exact}").status == "too_short"
    assert check_quote(exact, f"x {exact}").status == "confirmed"


def test_line_break_inside_quote_confirmed() -> None:
    """Перенос строки внутри цитаты не мешает подтверждению."""
    quote = "несмотря на кризис и падение рынка"
    result = check_quote(quote, SOURCE)
    assert result.status == "confirmed"


def test_different_dashes_confirmed() -> None:
    """Цитата с дефисом подтверждает источник с тире (и наоборот)."""
    hyphen_quote = "на 30% в год - несмотря на кризис"
    assert check_quote(hyphen_quote, SOURCE).status == "confirmed"
    en_dash_source = "Выручка – 120 млн рублей за год."
    assert check_quote("Выручка — 120 млн рублей", en_dash_source).status == "confirmed"


def test_paragraphs_split_and_anchor() -> None:
    """Абзац `#p2` — вторая группа строк через пустую строку."""
    paragraphs = split_paragraphs(SOURCE)
    assert len(paragraphs) == 2
    assert paragraph_anchor(SOURCE, 2) == "Вторая страница: выручка 120 млн рублей за прошлый год."
    assert paragraph_anchor(SOURCE, 9) is None


def _run(tmp_path: Path, artifact: str) -> Path:
    """Прогон с источником S-001 и артефактом, где есть цитата-ссылка."""
    run = tmp_path / "run"
    (run / "sources" / "raw").mkdir(parents=True)
    data = SOURCE.encode("utf-8")
    (run / "sources" / "raw" / "S-001.md").write_bytes(data)
    entry = {
        "source_id": "S-001",
        "file": "raw/S-001.md",
        "url": "",
        "retrieved": "2026-12-31",
        "kind": "документ",
        "license": "CC-BY-4.0",
        "sha256": sha256_bytes(data),
        "status": "требует проверки",
        "added_by": "analyst",
    }
    (run / "sources" / "manifest.jsonl").write_text(
        json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (run / "brief.md").write_text(
        "Бриф: приложение заметок, выручка компании растёт. " + artifact,
        encoding="utf-8",
    )
    return run


def test_check_sources_confirms_verbatim_quote(tmp_path: Path) -> None:
    """Встроенная проверка: дословная цитата `#p2` подтверждена."""
    run = _run(
        tmp_path,
        "Основание: «Вторая страница: выручка 120 млн рублей за прошлый год» (S-001#p2).\n",
    )
    result = check_run_sources(run)
    assert result.problems == []
    assert result.quotes_checked == 1
    assert result.quotes_confirmed == 1


def test_check_sources_flags_paraphrase_quote(tmp_path: Path) -> None:
    """Встроенная проверка: пересказ в цитате роняет гейт с причиной."""
    run = _run(
        tmp_path,
        "Основание: «Компания уверенно увеличивает прибыль каждый год» (S-001#p2).\n",
    )
    result = check_run_sources(run)
    assert result.quotes_confirmed == 0
    assert any("не найдена" in problem for problem in result.problems)


def test_absent_quote_fails_the_gate(tmp_path: Path) -> None:
    """Подтверждённая цитата, которой нет в источнике, роняет гейт (PFA-1.4)."""
    from check_sources import main

    run = _run(
        tmp_path,
        "Основание: «Компания уверенно увеличивает прибыль каждый год» (S-001#p2).\n",
    )
    result = check_run_sources(run)
    assert result.quotes_confirmed == 0
    assert result.problems
    assert main([str(run)]) == 1


def test_check_sources_flags_short_quote(tmp_path: Path) -> None:
    """Встроенная проверка: слишком короткая цитата — проблема `too_short`."""
    run = _run(tmp_path, "Основание: «рост» (S-001#p2).\n")
    result = check_run_sources(run)
    assert any("короче" in problem for problem in result.problems)


def test_check_sources_flags_unresolved_anchor(tmp_path: Path) -> None:
    """Якорь указывает на несуществующий абзац — проблема, а не «проверено»."""
    run = _run(
        tmp_path,
        "Основание: «Вторая страница: выручка 120 млн рублей за прошлый год» (S-001#p99).\n",
    )
    result = check_run_sources(run)
    assert any("абзац не найден" in problem for problem in result.problems)
    assert result.quotes_checked == 0
