"""Метрики hallucination_rate и evidence_coverage по находкам eval-ответов (ATOM-5.2).

Порт метрик atom-frontend-audit-agent (`evaluateGolden`):

- ``hallucination_rate`` — доля находок, которые заявляют подтверждение
  («подтверждено» / «confirmed»), но не дают источника: выдуманное подтверждение;
- ``evidence_coverage`` — доля находок с непустым основанием (``source`` /
  ``reason`` / ``why`` / ``evidence``).

Находки — элементы массивов ``findings`` из JSON-ответов ролей: fact-check
(``outputs.findings``) и critic (``findings``). Чистый stdlib.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from idea_to_spec.ollama_client import extract_json_object

#: Поля находки, которые считаются основанием (непустое — есть evidence).
EVIDENCE_FIELDS: tuple[str, ...] = ("source", "reason", "why", "evidence")

#: Статусы «утверждение подтверждено»: без ``source`` это выдуманное подтверждение.
CONFIRMED_STATUSES: tuple[str, ...] = ("подтверждено", "confirmed")


def _text(value: Any) -> str:
    """Строковое поле находки без пробелов по краям (нестрока → пустая строка)."""
    return value.strip() if isinstance(value, str) else ""


def extract_findings(output_text: str) -> list[dict[str, Any]]:
    """Извлечь находки из JSON-ответа роли.

    Ищет массив ``outputs.findings`` (fact-check), иначе ``findings`` верхнего
    уровня (critic).

    Args:
        output_text: Текст ответа модели (возможно, в markdown-обёртке).

    Returns:
        Список находок (объектов); пустой, если валидного JSON или массива нет.
    """
    payload = extract_json_object(output_text)
    if payload is None:
        return []
    candidates: list[Any] = []
    outputs = payload.get("outputs")
    if isinstance(outputs, Mapping):
        candidates.append(outputs.get("findings"))
    candidates.append(payload.get("findings"))
    for candidate in candidates:
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
    return []


def has_evidence(finding: Mapping[str, Any]) -> bool:
    """Есть ли у находки непустое основание (``source`` / ``reason`` / ``why`` / ``evidence``)."""
    return any(_text(finding.get(field)) for field in EVIDENCE_FIELDS)


def is_hallucinated(finding: Mapping[str, Any]) -> bool:
    """Заявлено подтверждение, но источника нет — выдуманное подтверждение."""
    status = _text(finding.get("status")).lower()
    return status in CONFIRMED_STATUSES and not _text(finding.get("source"))


def quality_metrics(findings: Iterable[Mapping[str, Any]]) -> dict[str, int | float]:
    """Посчитать hallucination_rate и evidence_coverage по набору находок.

    Args:
        findings: Находки из ``extract_findings`` (все ответы отчёта).

    Returns:
        Словарь счётчиков и метрик: ``findings``, ``with_evidence``,
        ``hallucinated``, ``evidence_coverage``, ``hallucination_rate``.
        Пустой набор даёт нулевые счётчики и нулевые метрики.
    """
    items = list(findings)
    total = len(items)
    if total == 0:
        return {
            "findings": 0,
            "with_evidence": 0,
            "hallucinated": 0,
            "evidence_coverage": 0.0,
            "hallucination_rate": 0.0,
        }
    with_evidence = sum(1 for finding in items if has_evidence(finding))
    hallucinated = sum(1 for finding in items if is_hallucinated(finding))
    return {
        "findings": total,
        "with_evidence": with_evidence,
        "hallucinated": hallucinated,
        "evidence_coverage": round(with_evidence / total, 4),
        "hallucination_rate": round(hallucinated / total, 4),
    }
