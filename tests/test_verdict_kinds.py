"""Виды отказа проверки цитаты и владелец исправления (PFA-1.3).

Зачем. Статус «не подтверждено» не отвечает на вопрос «что чинить». Донор
(`product_factory`, `verdicts.py`) даёт каждому виду одного владельца. Здесь
проверяется единственная таблица видов `verdicts.KINDS`: у каждого вида есть
подпись и владелец, новый `kind` в коде без записи в таблице роняет тест, а
таблица в методе совпадает с кодом.
"""

from __future__ import annotations

import re

from idea_to_spec import quantities, verdicts
from idea_to_spec.paths import REPO_ROOT

#: Файл проверки цитаты: из него берутся машинные `kind="…"` в коде.
QUOTE_CHECK = REPO_ROOT / "scripts" / "idea_to_spec" / "quote_check.py"

#: Метод с таблицей «вид отказа → владелец исправления».
METHOD = REPO_ROOT / "methods" / "fact-hypothesis-forecast.md"

#: Машинный вид отказа в коде: `kind="not_found"`.
_KIND_LITERAL = re.compile(r'kind="([a-z_]+)"')

#: Строка таблицы метода: первый столбец — вид в обратных кавычках.
_TABLE_KIND = re.compile(r"^\|\s*`([a-z_]+)`\s*\|", re.M)


def _code_kinds() -> set[str]:
    """Виды отказа, которые реально возвращает код.

    Returns:
        Множество машинных видов: `kind="…"` из `quote_check.py` и
        `quantities.KIND_NUMBER_MISMATCH`.
    """
    kinds = set(_KIND_LITERAL.findall(QUOTE_CHECK.read_text(encoding="utf-8")))
    kinds.add(quantities.KIND_NUMBER_MISMATCH)
    return kinds


def test_every_kind_in_code_is_in_the_table() -> None:
    """Новый вид отказа в коде без записи в таблице валит тест."""
    missing = _code_kinds() - set(verdicts.KINDS)
    assert not missing, f"виды отказа без записи в verdicts.KINDS: {sorted(missing)}"


def test_every_kind_has_label_and_fix() -> None:
    """У каждого вида таблицы есть подпись и названный владелец исправления."""
    for kind in verdicts.KINDS:
        assert verdicts.label_of(kind)
        assert verdicts.label_of(kind) != verdicts.FALLBACK_LABEL
        assert verdicts.fix_of(kind)
        assert verdicts.fix_of(kind) != "неизвестно"


def test_unknown_kind_is_named_not_hidden() -> None:
    """Неизвестный вид называется прямо, а не выдаётся за «прочее» в счёт."""
    assert verdicts.label_of("no-such-kind") == verdicts.FALLBACK_LABEL
    assert verdicts.fix_of("no-such-kind") == "неизвестно"


def test_method_table_lists_every_kind() -> None:
    """Таблица «вид отказа → владелец исправления» в методе совпадает с кодом."""
    text = METHOD.read_text(encoding="utf-8")
    table_kinds = set(_TABLE_KIND.findall(text))
    missing = set(verdicts.KINDS) - table_kinds
    assert not missing, f"в методе не описаны виды отказа: {sorted(missing)}"
    assert "Вид отказа" in text
    assert "Владелец исправления" in text
