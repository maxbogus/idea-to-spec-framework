"""Виды отказа проверки цитаты: подпись для человека и владелец исправления (PFA-1.3).

Зачем. Статус «не подтверждено» не отвечает на вопрос «что чинить». Донор
(`product_factory`, `verdicts.py`) даёт каждому виду отказа одного владельца:
промпт, схема, контекст, расчёт или проверка. Здесь единственная таблица
«вид → подпись и владелец».

Ключи совпадают с машинными именами в коде: `QuoteCheck.kind` (`quote_check.py`)
и `QuantityMatch.kind` / `KIND_NUMBER_MISMATCH` (`quantities.py`). Новый вид без
записи в таблице роняет `tests/test_verdict_kinds.py`.

Модуль на stdlib; подписи — по-русски: отчёт читает человек.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Кто чинит отказ. Один вид — один владелец: иначе строка «что чинить»
#: превращается в перечисление всего (как у донора).
FIX_PROMPT = "промпт"
FIX_SCHEMA = "схема"
FIX_CONTEXT = "контекст"
FIX_CALC = "расчёт"
FIX_CHECK = "проверка"

#: Машинные имена видов отказа (совпадают с `QuoteCheck.kind` / `quantities`).
KIND_NOT_FOUND = "not_found"
KIND_TOO_SHORT = "too_short"
KIND_NUMBER_MISMATCH = "number_mismatch"
KIND_NEGATION = "negation"
KIND_NO_RELEVANT_SOURCES = "no_relevant_sources"

#: Вид, которого нет в таблице. Называется прямо, а не «прочее».
UNKNOWN_KIND = "unclassified"
FALLBACK_LABEL = "прочее"


@dataclass(frozen=True)
class Kind:
    """Как вид отказа называется для человека и кто его чинит.

    Attributes:
        label: Подпись для отчёта.
        fix: Владелец исправления (промпт, схема, контекст, расчёт, проверка).
    """

    label: str
    fix: str


#: Таблица видов: вид → подпись и владелец исправления (единственное место).
#:
#: Ключи совпадают с машинными именами в коде. Новый вид без записи здесь
#: роняет `tests/test_verdict_kinds.py`.
KINDS: dict[str, Kind] = {
    KIND_NOT_FOUND: Kind("цитата не найдена дословно (пересказ)", FIX_PROMPT),
    KIND_TOO_SHORT: Kind("цитата короче минимума", FIX_PROMPT),
    KIND_NUMBER_MISMATCH: Kind("значение не сошлось с источником", FIX_CHECK),
    KIND_NEGATION: Kind("цитата искажает смысл отрицанием", FIX_PROMPT),
    KIND_NO_RELEVANT_SOURCES: Kind("нет релевантных источников", FIX_CONTEXT),
}


def label_of(kind: str) -> str:
    """Подпись вида для отчёта.

    Args:
        kind: Машинный вид отказа.

    Returns:
        Подпись из таблицы; для неизвестного вида — `FALLBACK_LABEL`.
    """

    found = KINDS.get(kind)
    return found.label if found is not None else FALLBACK_LABEL


def fix_of(kind: str) -> str:
    """Кто чинит отказ этого вида.

    Args:
        kind: Машинный вид отказа.

    Returns:
        Владелец исправления; для неизвестного вида — «неизвестно».
    """

    found = KINDS.get(kind)
    return found.fix if found is not None else "неизвестно"
