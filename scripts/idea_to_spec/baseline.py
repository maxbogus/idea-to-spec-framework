"""Baseline-diff проваленных кейсов: new / known / resolved (ATOM-5.1).

Порт приёма atom-frontend-audit-agent (`diffAgainstBaseline`): набор
стабильных идентификаторов «известных» провалов хранится в ``baseline.json``,
новый отчёт сравнивается с ним:

- ``new``      — провал, которого в baseline не было (регрессия или новый кейс);
- ``known``    — провал, уже известный по baseline;
- ``resolved`` — был в baseline, теперь проходит.

Идентификатор — ``id`` кейса eval (``CRIT-02-...``), а не позиция в отчёте:
перестановка строк в отчёте не делает known новым. Чистый stdlib.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

#: Версия формата ``baseline.json``.
BASELINE_VERSION = 1

#: Имя файла baseline по умолчанию (рядом с отчётами eval).
BASELINE_FILENAME = "baseline.json"


def build_baseline(failed_ids: Iterable[str]) -> dict[str, Any]:
    """Собрать baseline из идентификаторов проваленных кейсов.

    Args:
        failed_ids: Идентификаторы кейсов, провалившихся в прогоне.

    Returns:
        Словарь ``{"version": 1, "ids": [...]}`` с уникальными id по порядку.
    """
    return {"version": BASELINE_VERSION, "ids": sorted({str(case_id) for case_id in failed_ids})}


def load_baseline(path: Path) -> dict[str, Any]:
    """Прочитать baseline; пустой набор, если файла нет.

    Args:
        path: Путь к ``baseline.json``.

    Returns:
        Словарь ``{"version": ..., "ids": [...]}``.

    Raises:
        ValueError: Если файл не содержит списка ``ids``.
    """
    if not path.exists():
        return {"version": BASELINE_VERSION, "ids": []}
    payload = json.loads(path.read_text(encoding="utf-8"))
    ids = payload.get("ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise ValueError(f"baseline без списка ids: {path}")
    version = payload.get("version", BASELINE_VERSION)
    return {"version": int(version), "ids": [str(case_id) for case_id in ids]}


def save_baseline(path: Path, failed_ids: Iterable[str]) -> dict[str, Any]:
    """Записать baseline (отсортированный набор id) в JSON.

    Args:
        path: Куда писать.
        failed_ids: Идентификаторы проваленных кейсов.

    Returns:
        Записанный baseline.
    """
    baseline = build_baseline(failed_ids)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return baseline


def diff_against_baseline(
    current_failed: Iterable[str],
    baseline_ids: Iterable[str],
) -> dict[str, list[str]]:
    """Сравнить провалы текущего прогона с baseline.

    Args:
        current_failed: Проваленные кейсы текущего отчёта.
        baseline_ids: Идентификаторы из baseline.

    Returns:
        Словарь ``{"new": [...], "known": [...], "resolved": [...]}``;
        каждый список отсортирован.
    """
    current = {str(case_id) for case_id in current_failed}
    known_ids = {str(case_id) for case_id in baseline_ids}
    return {
        "new": sorted(current - known_ids),
        "known": sorted(current & known_ids),
        "resolved": sorted(known_ids - current),
    }
