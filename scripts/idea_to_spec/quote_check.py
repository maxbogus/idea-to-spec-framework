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

#: Минимальная длина цитаты (после нормализации): короче — не основание.
#: Одна константа для проверки и тестов (PFA-1.2).
MIN_QUOTE_CHARS = 20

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
    """

    status: QuoteStatus
    reason: str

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


def check_quote(
    quote: str,
    source_text: str,
    *,
    min_chars: int = MIN_QUOTE_CHARS,
) -> QuoteCheck:
    """Проверить дословность цитаты в тексте источника после нормализации.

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
        )
    if needle in normalize_text(source_text):
        return QuoteCheck(QUOTE_CONFIRMED, "цитата найдена в источнике дословно")
    return QuoteCheck(
        QUOTE_NOT_FOUND,
        "цитата не найдена в источнике дословно (пересказ не подтверждается)",
    )
