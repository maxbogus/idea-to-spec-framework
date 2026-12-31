"""Дословность цитаты после нормализации (PFA-0.4).

Зачем. Модель может написать связный текст, но не может процитировать статью,
которой нет. `subagents/fact-check.md` требует дословность, но проверяет её
сама модель — это и есть дыра в честности. Здесь проверка делается кодом:

- `normalize_text` — регистр, `ё` → `е`, кавычки всех видов к `"`, дефисы и
  тире к `-`, пробелы/переносы к одному пробелу, невидимые символы убираются;
- `check_quote` — ищет цитату в тексте источника после нормализации и отдаёт
  один из статусов: `confirmed` / `not_found` / `too_short` с причиной.

Пересказ не подтверждается: лемматизации нет, сравнение по точным словам
(семантическое совпадение — гипотеза, а не факт). Короткая цитата — не
основание (`MIN_QUOTE_CHARS`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from idea_to_spec.quantities import Quantity, compare_quantities, quantity_spans

#: Минимальная длина цитаты (после нормализации): короче — не основание.
#: Одна константа для проверки и тестов (PFA-1.2).
MIN_QUOTE_CHARS = 20

#: Отрицательные частицы: добавленная к утверждению источника — отказ (PFA-1.2).
NEGATION_TOKENS: frozenset[str] = frozenset({"не", "нет", "без"})

#: Пунктуация, снимаемая с краёв токена при поиске отрицания.
_TOKEN_PUNCT = ".,;:!?\"'()«»…-–—"

#: Статусы проверки цитаты.
QuoteStatus = Literal["confirmed", "not_found", "too_short"]
QUOTE_CONFIRMED: QuoteStatus = "confirmed"
QUOTE_NOT_FOUND: QuoteStatus = "not_found"
QUOTE_TOO_SHORT: QuoteStatus = "too_short"

#: Кавычки всех видов сводятся к одной двойной.
_QUOTE_CHARS = ("«", "»", "„", "“", "”", "‟", '"', "'", "‚", "‘", "’", "`")
_QUOTE_TRANSLATION = str.maketrans(dict.fromkeys(_QUOTE_CHARS, '"'))

#: Дефисы и тире всех видов сводятся к ASCII-дефису.
_DASH_CHARS = (
    "\u2010",  # hyphen
    "\u2011",  # non-breaking hyphen
    "\u2012",  # figure dash
    "\u2013",  # en dash
    "\u2014",  # em dash
    "\u2015",  # horizontal bar
    "\u2212",  # minus sign
)
_DASH_TRANSLATION = str.maketrans(dict.fromkeys(_DASH_CHARS, "-"))

#: Невидимые символы (zero-width, BOM, soft hyphen) — убираются.
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)

#: Ссылка-цитата в артефакте: «цитата» (S-001) или «цитата» (S-001#p3).
#: Кавычки — «ёлочки» или прямые двойные.
QUOTED_CITATION_RE = re.compile(
    r"(?:«(?P<guillemet>[^»]+)»|\"(?P<straight>[^\"]+)\")\s*"
    r"\(\s*(?P<source>S-\d+)(?:#p(?P<para>\d+))?\s*\)"
)


@dataclass(frozen=True)
class QuoteCheck:
    """Итог проверки одной цитаты.

    Attributes:
        status: `confirmed` | `not_found` | `too_short`.
        reason: Человекочитаемая причина.
        kind: Вид отказа (`not_found`, `too_short`, `number_mismatch`,
            `negation`) или пусто при подтверждении; см. `verdicts.KINDS`.
    """

    status: QuoteStatus
    reason: str
    kind: str = ""

    @property
    def confirmed(self) -> bool:
        """Цитата подтверждена."""
        return self.status == QUOTE_CONFIRMED


def normalize_text(text: str) -> str:
    """Нормализовать текст для сравнения цитаты с источником.

    Регистр, `ё` → `е`, кавычки всех видов → `"`, дефисы/тире → `-`,
    любые пробелы и переносы строк → один пробел, невидимые символы убраны.

    Args:
        text: Исходный текст (цитата или источник).

    Returns:
        Нормализованная строка.
    """
    lowered = text.casefold().replace("ё", "е")
    lowered = lowered.translate(_INVISIBLE)
    lowered = lowered.translate(_DASH_TRANSLATION)
    lowered = lowered.translate(_QUOTE_TRANSLATION)
    return re.sub(r"\s+", " ", lowered).strip()


def split_paragraphs(text: str) -> list[str]:
    """Разбить текст на абзацы (непустые группы строк через пустую строку).

    Args:
        text: Текст источника.

    Returns:
        Абзацы в порядке файла (нумерация с 1 в якоре `#pN`).
    """
    paragraphs: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip():
            current.append(line)
        elif current:
            paragraphs.append("\n".join(current))
            current = []
    if current:
        paragraphs.append("\n".join(current))
    return paragraphs


def paragraph_anchor(source_text: str, number: int) -> str | None:
    """Текст абзаца по номеру якоря `#pN`.

    Args:
        source_text: Текст источника.
        number: Номер абзаца (с 1).

    Returns:
        Текст абзаца или None, если такого абзаца нет.
    """
    paragraphs = split_paragraphs(source_text)
    if 1 <= number <= len(paragraphs):
        return paragraphs[number - 1]
    return None


_MARKER = "\u0000"


def strip_negations(normalized: str) -> str | None:
    """Убрать отрицательные частицы `не`/`нет`/`без` из нормализованного текста.

    Args:
        normalized: Нормализованный текст (нижний регистр, пробелы сжаты).

    Returns:
        Текст без частиц или None, если частиц не было.
    """
    tokens = normalized.split(" ")
    kept = [token for token in tokens if token.strip(_TOKEN_PUNCT) not in NEGATION_TOKENS]
    if len(kept) == len(tokens):
        return None
    return " ".join(kept).strip()


def _added_negation(needle: str, haystack: str) -> QuoteCheck | None:
    """Поймать добавленное отрицание: цитата с `не`/`нет`/`без` против источника.

    Точное вхождение такое не ловит: «выросло» — подстрока «не выросло».
    Если снятие частиц из цитаты даёт текст источника (точно или по числам с
    допуском), значит единственное отличие — добавленное отрицание: отказ.
    """
    stripped = strip_negations(needle)
    if stripped is None:
        return None
    reason = "цитата добавляет отрицание к утверждению источника (не/нет/без)"
    if stripped in haystack:
        return QuoteCheck(QUOTE_NOT_FOUND, reason, kind="negation")
    tolerant = _tolerant_number_match(stripped, haystack)
    if tolerant is not None and tolerant.confirmed:
        return QuoteCheck(QUOTE_NOT_FOUND, reason, kind="negation")
    return None


def _skeleton(text: str) -> tuple[str, list[Quantity]]:
    """Заменить числа на маркеры; вернуть скелет текста и список чисел."""
    quantities: list[Quantity] = []
    parts: list[str] = []
    last = 0
    for start, end, quantity in quantity_spans(text):
        parts.append(text[last:start])
        parts.append(_MARKER)
        quantities.append(quantity)
        last = end
    parts.append(text[last:])
    return "".join(parts), quantities


def _tolerant_number_match(needle: str, haystack: str) -> QuoteCheck | None:
    """Подтвердить цитату, если различие только в числах (допуск/масштаб).

    Сравниваются скелеты текста (числа → маркеры): совпадение скелета означает
    «текст тот же, отличаются только числа». Для каждой пары чисел действуют
    правила `quantities` (допуск, масштаб, единица).
    """
    quote_skeleton, quote_quantities = _skeleton(needle)
    if not quote_quantities:
        return None
    source_skeleton, source_quantities = _skeleton(haystack)
    failure: str | None = None
    position = source_skeleton.find(quote_skeleton)
    while position != -1:
        end = position + len(quote_skeleton)
        start_index = source_skeleton[:position].count(_MARKER)
        span_count = source_skeleton[position:end].count(_MARKER)
        candidates = source_quantities[start_index : start_index + span_count]
        if len(candidates) == len(quote_quantities):
            verdicts = [
                compare_quantities(quote_q, source_q)
                for quote_q, source_q in zip(quote_quantities, candidates, strict=True)
            ]
            if all(verdict.matched for verdict in verdicts):
                return QuoteCheck(
                    QUOTE_CONFIRMED,
                    "цитата подтверждена: числа совпали с допуском",
                )
            for verdict in verdicts:
                if not verdict.matched:
                    failure = verdict.reason
                    break
        position = source_skeleton.find(quote_skeleton, position + 1)
    if failure is not None:
        return QuoteCheck(QUOTE_NOT_FOUND, failure, kind="number_mismatch")
    return None


def check_quote(
    quote: str,
    source_text: str,
    *,
    min_chars: int = MIN_QUOTE_CHARS,
) -> QuoteCheck:
    """Проверить дословность цитаты в тексте источника после нормализации.

    Сначала — точное вхождение после нормализации. Если не нашлось, но
    различие только в числах — действуют правила `quantities` (допуск,
    масштаб, единица); при совпадении цитата подтверждается, при
    несовпадении — отказ `number_mismatch` с причиной.

    Args:
        quote: Цитата из артефакта.
        source_text: Текст источника (весь файл или абзац по якорю).
        min_chars: Минимальная длина цитаты (после нормализации).

    Returns:
        `QuoteCheck` со статусом `confirmed` / `not_found` / `too_short`.
    """
    needle = normalize_text(quote)
    if len(needle) < min_chars:
        return QuoteCheck(
            QUOTE_TOO_SHORT,
            f"цитата короче {min_chars} символов после нормализации ({len(needle)})",
            kind="too_short",
        )
    haystack = normalize_text(source_text)
    if needle in haystack:
        return QuoteCheck(QUOTE_CONFIRMED, "цитата найдена в источнике дословно")
    negation = _added_negation(needle, haystack)
    if negation is not None:
        return negation
    tolerant = _tolerant_number_match(needle, haystack)
    if tolerant is not None:
        return tolerant
    return QuoteCheck(
        QUOTE_NOT_FOUND,
        "цитата не найдена в источнике дословно (пересказ не подтверждается)",
        kind="not_found",
    )
