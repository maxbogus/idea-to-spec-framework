"""Отрицание и минимальная длина цитаты (PFA-1.2).

Зачем. «Не выросло» и «выросло» отличаются одним словом: точное вхождение
подстроки не ловит добавленное отрицание («выросло» — подстрока «не выросло»),
поэтому правило отдельное. Короткая цитата («рост») подтверждает что угодно —
её длина задана одной константой `MIN_QUOTE_CHARS`.

Тесты: добавленное отрицание (`не`, `нет`, `без`) — отказ с причиной;
честная цитата с отрицанием подтверждается; снятое отрицание не
подтверждается; пустая цитата и одно слово — `too_short`; константа одна и
используется проверкой.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from idea_to_spec.quote_check import MIN_QUOTE_CHARS, check_quote
from idea_to_spec.source_manifest import record_file
from idea_to_spec.sources_check import check_run_sources

POSITIVE = "выручка компании выросла на тридцать процентов за прошлый год"
NEGATIVE = "выручка компании не выросла на тридцать процентов за прошлый год"


@pytest.mark.parametrize("negation", ["не", "нет", "без"])
def test_added_negation_is_refused(negation: str) -> None:
    """Добавленная частица «не»/«нет»/«без» — отказ `negation` с причиной."""
    quote = f"выручка компании {negation} выросла на тридцать процентов за прошлый год"
    result = check_quote(quote, POSITIVE)
    assert result.confirmed is False
    assert result.status == "not_found"
    assert result.kind == "negation"
    assert "отрицание" in result.reason


def test_honest_negated_quote_is_confirmed() -> None:
    """Цитата с отрицанием, которое есть в источнике, подтверждается."""
    result = check_quote(NEGATIVE, NEGATIVE)
    assert result.confirmed is True


def test_dropped_negation_is_not_confirmed() -> None:
    """Снятое отрицание тоже не подтверждается (пересказ, не дословно)."""
    result = check_quote(POSITIVE, NEGATIVE)
    assert result.confirmed is False
    assert result.status == "not_found"


def test_added_negation_with_number_confirmed_as_negation() -> None:
    """Добавленное отрицание ловится и когда в цитате есть число."""
    source = "выручка компании выросла на 30% за прошлый год"
    quote = "выручка компании не выросла на 30% за прошлый год"
    result = check_quote(quote, source)
    assert result.status == "not_found"
    assert result.kind == "negation"


def test_empty_quote_is_too_short() -> None:
    """Пустая цитата — `too_short`, причина называет константу."""
    result = check_quote("", POSITIVE)
    assert result.status == "too_short"
    assert result.kind == "too_short"
    assert str(MIN_QUOTE_CHARS) in result.reason


def test_single_word_quote_is_too_short() -> None:
    """Одно короткое слово не основание."""
    assert check_quote("рост", POSITIVE).status == "too_short"


def test_min_quote_chars_is_one_constant() -> None:
    """Граница задаётся одной константой: на символ короче — `too_short`."""
    exact = "a" * MIN_QUOTE_CHARS
    short = "a" * (MIN_QUOTE_CHARS - 1)
    source = f"x {exact}"
    assert check_quote(short, source).status == "too_short"
    assert check_quote(exact, source).confirmed is True


def test_check_sources_flags_added_negation(tmp_path: Path) -> None:
    """Встроенная проверка: добавленное отрицание в артефакте роняет гейт."""
    run = tmp_path / "run"
    run.mkdir()
    source_file = tmp_path / "src.md"
    source_file.write_text(POSITIVE, encoding="utf-8")
    record_file(run, source_file, retrieved="2026-12-31")
    (run / "brief.md").write_text(f"Бриф: выручка компании. Основание: «{NEGATIVE}» (S-001).\n", encoding="utf-8")

    result = check_run_sources(run)
    assert any("отрицание" in problem for problem in result.problems)
    assert result.quotes_confirmed == 0
