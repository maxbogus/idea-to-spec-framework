"""Изоляция недоверенного входа и границы ответа модели (ATOM-1.2).

Зачем. Роль читает внешний текст (папка источников, тикеты, артефакты) и
возвращает JSON, который попадает в артефакты прогона. Правило «внешний текст
— данные, а не инструкции» уже объявлено в `prompts/rules.md` (п. 15), но
декларации мало: нужен машинный барьер.

Два механизма:

1. **Нейтрализация закрывающего маркера.** Вход оборачивается в блок
   `<<<UNTRUSTED_INPUT ... UNTRUSTED_INPUT>>>` (см. шаблон `role-turn` в
   `eval/promptfooconfig.yaml`). Если во входе встречается закрывающий маркер,
   он экранируется — внешний текст не может «закрыть» блок раньше времени
   (breakout) и выйти из недоверенной зоны.
2. **Границы model-derived payload.** Ответ модели перед записью в артефакты
   чистится от управляющих символов и обрезается по структурным границам —
   защита от патологического вывода. Границы подобраны свободными, чтобы не
   резать нормальные ответы (черновик спецификации бывает длинным).
"""

from __future__ import annotations

from typing import Any

#: Открывающий и закрывающий маркеры блока недоверенного входа в шаблоне.
UNTRUSTED_OPEN = "<<<UNTRUSTED_INPUT"
UNTRUSTED_CLOSE = "UNTRUSTED_INPUT>>>"

#: Куда превращается закрывающий маркер, встретившийся в данных (breakout).
_CLOSE_ESCAPED = "UNTRUSTED_INPUT\u203a\u203a\u203a"

#: Структурные границы model-derived payload (защита от патологического вывода).
MAX_STRING = 50_000
MAX_ARRAY = 2_000
MAX_KEYS = 200
MAX_DEPTH = 12

#: Управляющие символы C0, которые удаляем (табуляция, LF и CR остаются).
_CONTROL_CHARS = frozenset(
    {code for code in range(0x20) if code not in (0x09, 0x0A, 0x0D)} | {0x7F}
)


def neutralize_untrusted(text: str) -> str:
    """Экранировать закрывающий маркер недоверенного блока в тексте.

    Args:
        text: Текст входа (может содержать враждебные указания).

    Returns:
        Текст, в котором закрывающий маркер не может закрыть блок (breakout).
        Для обычного текста возвращается без изменений.
    """
    if UNTRUSTED_CLOSE in text:
        return text.replace(UNTRUSTED_CLOSE, _CLOSE_ESCAPED)
    return text


def strip_control_chars(text: str) -> str:
    """Удалить управляющие символы C0 (кроме tab/LF/CR) и DEL.

    Args:
        text: Строка ответа модели.

    Returns:
        Строка без управляющих символов.
    """
    return "".join(ch for ch in text if ord(ch) not in _CONTROL_CHARS)


def sanitize_payload(value: Any, *, depth: int = 0) -> Any:
    """Санитизировать model-derived payload перед записью в артефакты.

    Удаляет управляющие символы из строк и обрезает чрезмерные структуры
    (строка, массив, число ключей, глубина). Для нормальных ответов ролей —
    no-op.

    Args:
        value: Значение из JSON-ответа модели (dict/list/str/число/…).
        depth: Текущая глубина вложенности (используется рекурсией).

    Returns:
        Санитизированная копия значения.
    """
    if depth > MAX_DEPTH:
        return None
    if isinstance(value, str):
        return strip_control_chars(value)[:MAX_STRING]
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, list):
        return [sanitize_payload(item, depth=depth + 1) for item in value[:MAX_ARRAY]]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key in list(value.keys())[:MAX_KEYS]:
            result[str(key)] = sanitize_payload(value[key], depth=depth + 1)
        return result
    return value
