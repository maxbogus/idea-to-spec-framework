"""Числа с допуском, масштабом и единицей (PFA-1.1).

Зачем. Число — самое хрупкое основание: «77,3» и «77,26» описывают одно и
то же, а «78,0» и «77,26» — уже нет. Донор (`quantities.py`) делает это
правилом, а не доверием к модели.

Правила:

- **масштаб**: `тыс`/`тысяч` × 1e3, `млн`/`миллион` × 1e6, `млрд`/`миллиард`
  × 1e9 — величины сводятся к одной перед сравнением;
- **допуск**: `0.1` (в единицах меньшего масштаба) для величин ≥ 1; для
  величин меньше 1 абсолютный допуск выключен (`0,2` не подтверждает `0,1`);
- **единица**: `%`, `‰`, `руб` (в т.ч. `₽`), `$`, `€` — несовпадение единицы
  отказ с причиной;
- сравнение по точному равенству после масштаба или по допуску — «примерно
  равно» не используется.

Модуль на stdlib; даты и периоды — не эта задача.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Допуск для величин ≥ 1 и порог, ниже которого абсолютный допуск выключен.
TOLERANCE = 0.1
TOLERANCE_MIN_MAGNITUDE = 1.0

_NUM = r"\d+(?:[.,]\d+)?"
_SCALE = r"тыс\w*|тысяч\w*|млн|миллион\w*|млрд|миллиард\w*"
_UNIT = r"%|‰|₽|\$|€|руб\w*\.?"

#: Число с необязательными масштабом и единицей. Не части слов/дефисов:
#: `FR-8` и `S-001` числами не считаются.
QUANTITY_RE = re.compile(
    rf"(?<![\w-])(?P<num>{_NUM})"
    rf"(?:\s*(?P<scale>{_SCALE}))?"
    rf"(?:\s*(?P<unit>{_UNIT}))?"
    rf"(?![\w-])"
)

#: Вид отказа сравнения чисел (для таблицы видов PFA-1.3).
KIND_NUMBER_MISMATCH = "number_mismatch"


@dataclass(frozen=True)
class Quantity:
    """Число из текста с масштабом и единицей.

    Attributes:
        written: Число, как оно написано (без масштаба).
        scale: Множитель масштаба (1, 1e3, 1e6, 1e9).
        unit: Нормализованная единица (`%`, `‰`, `руб`, `$`, `€` или пусто).
        raw: Исходный фрагмент.
    """

    written: float
    scale: float
    unit: str
    raw: str

    @property
    def value(self) -> float:
        """Величина после применения масштаба."""
        return self.written * self.scale


@dataclass(frozen=True)
class QuantityMatch:
    """Итог сравнения двух чисел.

    Attributes:
        matched: Числа совпадают (с учётом допуска, масштаба и единицы).
        kind: Вид отказа (`number_mismatch`) или пусто при совпадении.
        reason: Человекочитаемая причина.
    """

    matched: bool
    kind: str
    reason: str


def _parse_number(raw: str) -> float:
    """Разобрать число с запятой или точкой (`77,26` → 77.26)."""
    return float(raw.replace(",", "."))


def _scale_multiplier(scale: str | None) -> float:
    """Множитель масштабного слова (`тыс`/`млн`/`млрд` и словоформы)."""
    if not scale:
        return 1.0
    token = scale.lower()
    if token.startswith("тыс"):
        return 1e3
    if token.startswith("млн") or token.startswith("миллион"):
        return 1e6
    if token.startswith("млрд") or token.startswith("миллиард"):
        return 1e9
    return 1.0


def _normalize_unit(unit: str | None) -> str:
    """Нормализовать единицу (`₽`/`рублей` → `руб`, `%` как есть)."""
    if not unit:
        return ""
    token = unit.lower().rstrip(".")
    if token == "₽" or token.startswith("руб"):
        return "руб"
    return token


def _quantity_from_match(match: re.Match[str]) -> Quantity:
    """Собрать `Quantity` из совпадения `QUANTITY_RE`."""
    return Quantity(
        written=_parse_number(match.group("num")),
        scale=_scale_multiplier(match.group("scale")),
        unit=_normalize_unit(match.group("unit")),
        raw=match.group(0),
    )


def quantity_spans(text: str) -> list[tuple[int, int, Quantity]]:
    """Найти числа в тексте с позициями (для сравнения цитаты).

    Args:
        text: Нормализованный текст (нижний регистр).

    Returns:
        Список «начало, конец, число» в порядке текста.
    """
    return [(m.start(), m.end(), _quantity_from_match(m)) for m in QUANTITY_RE.finditer(text)]


def extract_quantities(text: str) -> list[Quantity]:
    """Извлечь числа из текста (запятая/точка, проценты, масштабы).

    Args:
        text: Текст (цитата или источник).

    Returns:
        Числа в порядке текста.
    """
    lowered = text.lower()
    return [quantity for _start, _end, quantity in quantity_spans(lowered)]


def numbers_match(a: float, b: float) -> bool:
    """Совпадают ли два числа с допуском (в одной величине/масштабе).

    Точное равенство — да. Иначе допуск `TOLERANCE` только для величин ≥ 1:
    для величин меньше 1 абсолютный допуск выключен.

    Args:
        a: Первое число (после масштаба).
        b: Второе число (после масштаба).

    Returns:
        True, если числа совпадают.
    """
    if a == b:
        return True
    if max(abs(a), abs(b)) < TOLERANCE_MIN_MAGNITUDE:
        return False
    return abs(a - b) <= TOLERANCE + 1e-9


def compare_quantities(quote: Quantity, source: Quantity) -> QuantityMatch:
    """Сравнить число цитаты с числом источника (единица, масштаб, допуск).

    Args:
        quote: Число из цитаты.
        source: Число из источника.

    Returns:
        `QuantityMatch`: совпадение или отказ `number_mismatch` с причиной
        (несовпадение единицы — тоже отказ с понятным текстом).
    """
    if quote.unit != source.unit:
        return QuantityMatch(
            matched=False,
            kind=KIND_NUMBER_MISMATCH,
            reason=f"единица не совпадает: «{quote.unit or '—'}» ≠ «{source.unit or '—'}»",
        )
    if quote.value == source.value:
        return QuantityMatch(matched=True, kind="", reason="число совпадает")
    written_max = max(abs(quote.written), abs(source.written))
    if written_max < TOLERANCE_MIN_MAGNITUDE:
        return QuantityMatch(
            matched=False,
            kind=KIND_NUMBER_MISMATCH,
            reason=(
                f"число не совпадает: {quote.written:g} ≠ {source.written:g} "
                "(для величин меньше 1 допуск выключен)"
            ),
        )
    tolerance = TOLERANCE * min(quote.scale, source.scale)
    if abs(quote.value - source.value) <= tolerance + 1e-9:
        return QuantityMatch(matched=True, kind="", reason="число совпадает с допуском")
    return QuantityMatch(
        matched=False,
        kind=KIND_NUMBER_MISMATCH,
        reason=(
            f"число не совпадает: {quote.written:g} ≠ {source.written:g} "
            f"(допуск {TOLERANCE:g})"
        ),
    )
