"""Числа с допуском, масштабом и единицей (PFA-1.1).

Зачем. «77,3» и «77,26» — одно и то же основание, а «78,0» и «77,26» — уже
нет; масштабы `тыс`/`млн`/`млрд` сводятся к одной величине; для величин
меньше 1 абсолютный допуск выключен; несовпадение единицы — отказ с причиной.
Тесты фиксируют эти четыре правила и встраивание в проверку цитаты.
"""

from __future__ import annotations

from idea_to_spec.quantities import (
    KIND_NUMBER_MISMATCH,
    QuantityMatch,
    compare_quantities,
    extract_quantities,
    numbers_match,
)
from idea_to_spec.quote_check import check_quote

SOURCE_NUMBERS = "выручка компании составила 77,26 млн рублей за прошлый год"


def _cmp(quote_text: str, source_text: str) -> QuantityMatch:
    """Сравнить первое число цитаты с первым числом источника."""
    quote = extract_quantities(quote_text)[0]
    source = extract_quantities(source_text)[0]
    return compare_quantities(quote, source)


def test_77_3_confirms_77_26() -> None:
    """«77,3» подтверждает «77,26» (допуск 0.1 для величин ≥ 1)."""
    assert _cmp("77,3", "77,26").matched is True


def test_78_0_does_not_confirm_77_26() -> None:
    """«78,0» не подтверждает «77,26»: разница больше допуска."""
    verdict = _cmp("78,0", "77,26")
    assert verdict.matched is False
    assert verdict.kind == KIND_NUMBER_MISMATCH


def test_scales_reduce_to_one_value() -> None:
    """`тыс`/`млн`/`млрд` сводятся к одной величине перед сравнением."""
    assert _cmp("1,5 млн", "1500000").matched is True
    assert _cmp("2 тыс", "2000").matched is True
    assert _cmp("3 млрд", "3000000000").matched is True
    assert _cmp("1,5 млн", "1500 тыс").matched is True


def test_below_one_tolerance_disabled() -> None:
    """Для величин меньше 1 абсолютный допуск выключен: 0,2 ≠ 0,1."""
    assert _cmp("0,2", "0,1").matched is False
    assert _cmp("0,24", "0,2").matched is False


def test_unit_mismatch_refused_with_reason() -> None:
    """Несовпадение единицы — отказ с понятной причиной."""
    percent_vs_none = _cmp("30%", "30")
    assert percent_vs_none.matched is False
    assert "единица" in percent_vs_none.reason
    percent_vs_rub = _cmp("30%", "30 руб")
    assert percent_vs_rub.matched is False
    assert "единица" in percent_vs_rub.reason


def test_currency_units_normalized() -> None:
    """`₽` и `рублей` — одна единица `руб`; сравнение проходит."""
    quantities = extract_quantities("100 ₽ и 200 рублей")
    assert [quantity.unit for quantity in quantities] == ["руб", "руб"]
    assert _cmp("100 ₽", "100 рублей").matched is True


def test_extracts_comma_dot_percent_scale() -> None:
    """Извлечение: запятая/точка, проценты, масштабы."""
    quantities = extract_quantities("рост 30% за 1,5 млн и 2.5 тыс")
    assert len(quantities) == 3
    assert quantities[0].unit == "%"
    assert quantities[1].value == 1.5e6
    assert quantities[2].value == 2.5e3


def test_ids_are_not_numbers() -> None:
    """Идентификаторы вроде `FR-8` и `S-001` числами не считаются."""
    assert extract_quantities("FR-8 и S-001, дата 2026-12-31") == []


def test_numbers_match_rule() -> None:
    """Прямое правило допуска: ≥1 — 0.1; <1 — точное равенство."""
    assert numbers_match(77.3, 77.26) is True
    assert numbers_match(78.0, 77.26) is False
    assert numbers_match(0.2, 0.1) is False
    assert numbers_match(1.0, 1.05) is True
    assert numbers_match(2, 2) is True


def test_quote_with_rounded_number_confirmed() -> None:
    """Цитата с «77,3» подтверждает источник «77,26»."""
    result = check_quote("выручка компании составила 77,3 млн рублей", SOURCE_NUMBERS)
    assert result.confirmed is True


def test_quote_with_wrong_number_not_confirmed() -> None:
    """Цитата с «78,0» не подтверждается: отказ `number_mismatch`."""
    result = check_quote("выручка компании составила 78,0 млн рублей", SOURCE_NUMBERS)
    assert result.status == "not_found"
    assert result.kind == "number_mismatch"
    assert "не совпадает" in result.reason


def test_quote_with_scale_confirmed() -> None:
    """Цитата «1,5 млн» подтверждает источник «1500000»."""
    result = check_quote("выручка 1,5 млн рублей", "выручка 1500000 рублей")
    assert result.confirmed is True
