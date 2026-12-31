"""Обязательные quality-gates прогона: семантика «na = fail» (ATOM-5.4).

Порт atom-frontend-audit-agent (`quality-gates.ts`): гейты соответствия
прогона проверяют не переходы стадий, а «прогон соответствует политике» —
наличие артефактов и числовые метрики.

Типы гейтов (адаптировано к ITSF: атомов `asset`/`package-present` →
`artifact-present`):

- ``artifact-present`` — файл есть в каталоге прогона (``path``);
- ``metric`` — метрика измерена (``metric`` есть в контексте);
- ``limit`` — измеренная метрика не превышает ``max``.

Семантика «не сработал = фейл»: у обязательного гейта (``mandatory``, по
умолчанию ``true``) статус ``na`` (измерения нет) — провал; провал
обязательного гейта даёт вердикт ``fail``. Необязательные гейты
(``mandatory: false``) на вердикт не влияют — только попадают в отчёт.

Политика: ``DEFAULT_QUALITY_GATES`` + override из ``<run>/quality-gates.json``
(мерж по ``id``); формат — ``templates/quality-gates.schema.json``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

#: Допустимые типы гейтов (совпадают с `templates/quality-gates.schema.json`).
GATE_TYPES: frozenset[str] = frozenset({"artifact-present", "metric", "limit"})

#: Статусы измерения гейта.
GATE_STATUSES: frozenset[str] = frozenset({"pass", "fail", "na"})

#: Файл override-политики в каталоге прогона.
OVERRIDE_FILENAME = "quality-gates.json"

#: Дефолтная обязательная политика: ядро артефактов полного прогона.
DEFAULT_QUALITY_GATES: dict[str, Any] = {
    "version": 1,
    "gates": [
        {"id": "artifact-brief", "type": "artifact-present", "path": "brief.md"},
        {"id": "artifact-spec", "type": "artifact-present", "path": "spec.md"},
        {
            "id": "artifact-validation",
            "type": "artifact-present",
            "path": "validation-report.md",
        },
    ],
}


def _gate_problems(index: int, gate: Any) -> list[str]:
    """Проблемы одного гейта политики (без проверки уникальности id).

    Args:
        index: Индекс гейта в списке ``gates``.
        gate: Разобранный элемент списка.

    Returns:
        Список проблем; пустой — гейт корректен.
    """
    where = f"gates[{index}]"
    if not isinstance(gate, Mapping):
        return [f"{where}: гейт должен быть объектом"]
    problems: list[str] = []
    gate_id = gate.get("id")
    if not isinstance(gate_id, str) or not gate_id.strip():
        problems.append(f"{where}: id должен быть непустой строкой")
    gtype = gate.get("type")
    if gtype not in GATE_TYPES:
        problems.append(f"{where}: неизвестный тип {gtype!r} (artifact-present|metric|limit)")
    if "mandatory" in gate and not isinstance(gate["mandatory"], bool):
        problems.append(f"{where}: mandatory должен быть boolean")
    if gtype == "artifact-present":
        path = gate.get("path")
        if not isinstance(path, str) or not path.strip():
            problems.append(f"{where}: artifact-present без path")
    if gtype in {"metric", "limit"}:
        metric = gate.get("metric")
        if not isinstance(metric, str) or not metric.strip():
            problems.append(f"{where}: {gtype} без metric")
    if gtype == "limit" and not isinstance(gate.get("max"), (int, float)):
        problems.append(f"{where}: limit без max (число)")
    return problems


def validate_policy(raw: Any) -> list[str]:
    """Проверить политику quality-gates (та же структура, что в JSON-схеме).

    Args:
        raw: Разобранная политика (словарь из JSON/YAML).

    Returns:
        Список проблем; пустой — политика валидна.
    """
    if not isinstance(raw, Mapping):
        return ["политика должна быть объектом"]
    problems: list[str] = []
    if raw.get("version") != 1:
        problems.append("version должен быть 1")
    gates = raw.get("gates")
    if not isinstance(gates, list) or not gates:
        problems.append("gates должен быть непустым списком")
        return problems
    seen: set[str] = set()
    for index, gate in enumerate(gates):
        problems.extend(_gate_problems(index, gate))
        if isinstance(gate, Mapping):
            gate_id = gate.get("id")
            if isinstance(gate_id, str) and gate_id in seen:
                problems.append(f"gates[{index}]: id {gate_id!r} повторяется")
            if isinstance(gate_id, str):
                seen.add(gate_id)
    return problems


def merge_policy(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Слить политики по ``id``: гейт override заменяет дефолтный с тем же id.

    Args:
        base: Базовая (дефолтная) политика.
        override: Политика-надстройка из прогона.

    Returns:
        Новая политика: гейты дефолта и override без дублей по ``id``.
    """
    merged: dict[str, dict[str, Any]] = {}
    for gate in base.get("gates", []):
        gate_map = cast(Mapping[str, Any], gate)
        merged[str(gate_map["id"])] = dict(gate_map)
    for gate in override.get("gates", []):
        gate_map = cast(Mapping[str, Any], gate)
        merged[str(gate_map["id"])] = dict(gate_map)
    return {"version": 1, "gates": list(merged.values())}


def load_policy(run_dir: Path) -> dict[str, Any]:
    """Политика прогона: дефолт + override из ``<run>/quality-gates.json``.

    Args:
        run_dir: Каталог прогона.

    Returns:
        Политика (дефолт, поверх — валидный override).

    Raises:
        ValueError: Если override не проходит ``validate_policy``.
    """
    override_path = Path(run_dir) / OVERRIDE_FILENAME
    if not override_path.exists():
        return {
            "version": 1,
            "gates": [
                dict(cast(Mapping[str, Any], gate))
                for gate in DEFAULT_QUALITY_GATES["gates"]
            ],
        }
    raw = json.loads(override_path.read_text(encoding="utf-8"))
    problems = validate_policy(raw)
    if problems:
        raise ValueError("override quality-gates невалиден: " + "; ".join(problems))
    return merge_policy(DEFAULT_QUALITY_GATES, cast(Mapping[str, Any], raw))


def _gate_measurement(
    gate: Mapping[str, Any],
    run_dir: Path,
    metrics: Mapping[str, float | None],
) -> tuple[str, dict[str, Any]]:
    """Измерить один гейт: статус ``pass|fail|na`` и доказательство.

    Args:
        gate: Описание гейта.
        run_dir: Каталог прогона.
        metrics: Измеренные метрики для ``metric`` / ``limit``.

    Returns:
        Пара (статус, evidence).
    """
    gtype = str(gate.get("type") or "")
    if gtype == "artifact-present":
        rel_path = str(gate.get("path") or "")
        exists = bool(rel_path) and (run_dir / rel_path).is_file()
        return ("pass" if exists else "fail"), {"path": rel_path, "exists": exists}
    if gtype == "metric":
        key = str(gate.get("metric") or "")
        value = metrics.get(key)
        return ("pass" if value is not None else "na"), {"metric": key, "value": value}
    if gtype == "limit":
        key = str(gate.get("metric") or "")
        value = metrics.get(key)
        raw_max = gate.get("max")
        if not isinstance(raw_max, (int, float)):
            return "na", {"metric": key, "reason": "limit без max"}
        limit = float(raw_max)
        if value is None:
            return "na", {"metric": key, "value": None, "max": limit}
        return (
            "pass" if float(value) <= limit else "fail",
            {"metric": key, "value": float(value), "max": limit},
        )
    return "na", {"reason": f"неизвестный тип гейта {gtype!r}"}


def evaluate_quality_gates(
    policy: Mapping[str, Any],
    run_dir: Path,
    metrics: Mapping[str, float | None] | None = None,
) -> dict[str, Any]:
    """Проиграть политику quality-gates по каталогу прогона.

    Args:
        policy: Политика (из ``load_policy``).
        run_dir: Каталог прогона (``output/<run>``).
        metrics: Измеренные метрики для ``metric`` / ``limit`` гейтов.

    Returns:
        Словарь ``results`` (по гейту), ``failed`` (id проваленных mandatory)
        и ``verdict`` (``pass`` | ``fail``).
    """
    measured = dict(metrics or {})
    results: list[dict[str, Any]] = []
    for gate in policy.get("gates", []):
        gate_map = cast(Mapping[str, Any], gate)
        mandatory = bool(gate_map.get("mandatory", True))
        status, evidence = _gate_measurement(gate_map, Path(run_dir), measured)
        results.append(
            {
                "id": gate_map["id"],
                "type": gate_map["type"],
                "mandatory": mandatory,
                "status": status,
                "passed": status == "pass",
                "evidence": evidence,
            }
        )
    failed = sorted(
        str(item["id"]) for item in results if item["mandatory"] and not item["passed"]
    )
    return {"results": results, "failed": failed, "verdict": "fail" if failed else "pass"}


def render(result: Mapping[str, Any]) -> str:
    """Текст отчёта: строка на гейт и итоговый вердикт.

    Args:
        result: Результат ``evaluate_quality_gates``.

    Returns:
        Человекочитаемый отчёт.
    """
    lines = ["Quality gates:"]
    for item in result.get("results", []):
        mark = "ok" if item["passed"] else ("FAIL" if item["mandatory"] else "skip")
        lines.append(f"  {item['id']!s:<24} {item['status']!s:<4} {mark}")
    failed = result.get("failed", [])
    lines.append(f"Вердикт: {result.get('verdict')} (провалено mandatory: {len(failed)})")
    return "\n".join(lines)
