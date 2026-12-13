"""Вызов роли-гейта, ремонт контракта и слияние вердиктов — E2E-GATES-0.5.

Зачем. Модель путает `na` с `fail` (ставит `na` на условные пункты и тут же
пишет их в `missing`), а на машинных пунктах выдумывает провалы (F047). Здесь
три механизма:

- `merge_verdicts` — вердикт = машинные статусы (код) + семантические (модель);
  при расхождении побеждает код. `missing`/`status` пересобираются из итога,
  поэтому гейт-печать и ложный провал машинного пункта не проходят;
- `detect_evidence_contradictions` — ловит провал, в котором `evidence` цитирует
  подтверждение (формальный контракт такое пропускает);
- `run_gate` — вызов роли с подачей 0.4, `validate_gate_payload` и **одним**
  ремонтным повтором с домен-подсказкой `GATE_REPAIR_SUFFIX` (общий
  `REPAIR_SUFFIX` про JSON, здесь ломается контракт вердикта).

Транспорт модели инъектируется (`call_model`) — модуль не тянет Ollama, поэтому
тестируется без живой модели; цикл гейтов и реальный вызов модели — задача L3.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from idea_to_spec.gate_checklists import (
    gate_spec,
    render_gate_submission,
    validate_gate_payload,
)
from idea_to_spec.paths import REPO_ROOT

#: Домен-подсказка ремонтного повтора (не общий REPAIR_SUFFIX: тот про JSON).
GATE_REPAIR_SUFFIX = (
    "\n\nПРЕДЫДУЩИЙ ОТВЕТ НАРУШИЛ КОНТРАКТ ГЕЙТА. Верни ТОЛЬКО JSON-объект гейта: "
    "в checks[] ровно по одной записи на каждый id чеклиста, без пропусков и лишних "
    "id; status=passed только если все пункты pass, а na — лишь у пунктов [допустим na]; "
    "missing — отсортированные id проваленных пунктов; при failed укажи return_to из "
    "списка КУДА ВОЗВРАЩАТЬ, при passed — пустую строку."
)

#: Маркер цитирования/подтверждения и маркер отрицания для детектора.
_CONFIRM_RE = re.compile(
    r"(\bесть\b|\bприсутств\w*|\bподтвержд\w*|\bсодержит\b|\bзаполнен\w*|"
    r"\bимеется\b|\bвидно\b|\bуказан\w*|«[^»]+»|`[^`]+`)",
    re.I,
)
_NEGATION_RE = re.compile(r"\b(нет|не|отсутств\w*|без)\b", re.I)

#: Блок ```json … ``` или первый {...} — на случай текста вокруг JSON.
_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


@dataclass(frozen=True)
class GateRunResult:
    """Итог прогона одного гейта.

    Attributes:
        gate: Имя гейта.
        payload: Итоговый (слитый) вердикт или None, если контракт не выполнен.
        problems: Проблемы контракта и детектора (пусто — всё сходится).
        overrides: Расхождения «модель → код», где победил код (аудит).
        attempts: Сколько вызовов модели сделано (1 — без ремонта).
        raw_responses: Сырые ответы модели по попыткам.
    """

    gate: str
    payload: dict[str, Any] | None
    problems: list[str]
    overrides: list[str]
    attempts: int
    raw_responses: list[str]

    @property
    def ok(self) -> bool:
        """Гейт согласован: вердикт есть и проблем нет."""
        return self.payload is not None and not self.problems


def _loads_payload(text: str) -> dict[str, Any] | None:
    """Разобрать JSON-объект вердикта из текста ответа.

    Args:
        text: Сырой ответ модели.

    Returns:
        Разобранный объект или None, если JSON не найден.
    """
    stripped = text.strip()
    candidates: list[str] = []
    block = _JSON_BLOCK_RE.search(stripped)
    if block is not None:
        candidates.append(block.group(1))
    candidates.append(stripped)
    start, end = stripped.find("{"), stripped.rfind("}")
    if start != -1 and end > start:
        candidates.append(stripped[start : end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return cast(dict[str, Any], parsed)
    return None


def merge_verdicts(
    gate_name: str,
    model_payload: Any,
    machine_verdicts: Mapping[str, tuple[str, str]] | None = None,
    root: Path | None = None,
) -> tuple[dict[str, Any] | None, list[str], list[str]]:
    """Слить машинные вердикты в чек-лист; при расхождении побеждает код.

    Args:
        gate_name: Имя гейта.
        model_payload: Ответ модели (с `checks[]`).
        machine_verdicts: Вердикты кода «id → (status, reason)». Пункты вне
            отображения остаются за моделью (семантические).
        root: Корень репозитория.

    Returns:
        Тройка (итоговый вердикт | None, проблемы контракта, расхождения
        «модель → код»). Проблемы пусты, если итог согласован.
    """
    spec = gate_spec(gate_name, root)
    overrides: list[str] = []
    if not isinstance(model_payload, dict):
        return None, ["ответ гейта — не JSON-объект"], overrides
    raw_checks = model_payload.get("checks")
    if not isinstance(raw_checks, list):
        return None, ["checks пуст: вердикта по пунктам нет"], overrides
    model_by_id: dict[str, dict[str, Any]] = {}
    for raw_check in raw_checks:
        if isinstance(raw_check, dict) and raw_check.get("id"):
            model_by_id[str(raw_check["id"])] = cast(dict[str, Any], raw_check)

    verdicts = machine_verdicts or {}
    final_checks: list[dict[str, Any]] = []
    for item in spec.items:
        model_check = model_by_id.get(item.id)
        code = verdicts.get(item.id)
        if item.machine and code is not None:
            code_status, code_reason = code[0], code[1] if len(code) > 1 else ""
            model_status = str((model_check or {}).get("status") or "")
            if model_status and model_status != code_status:
                overrides.append(f"{item.id}: модель {model_status} → код {code_status}")
            check: dict[str, Any] = {"id": item.id, "status": code_status}
            if code_status == "na":
                check["reason"] = code_reason or "пункт не применим к входу"
                check["evidence"] = ""
            else:
                # Для машинного пункта решает код: evidence — причина кода или
                # пометка «проверено кодом», а не evidence модели (иначе в pass
                # уехал бы текст её ложного провала).
                check["evidence"] = code_reason or "проверено кодом"
            final_checks.append(check)
            continue
        if model_check is None:
            continue  # пропуск пункта отметит validate_gate_payload ниже
        status = str(model_check.get("status") or "")
        check = {
            "id": item.id,
            "status": status,
            "evidence": str(model_check.get("evidence") or ""),
        }
        if status == "na":
            check["reason"] = str(model_check.get("reason") or "")
        final_checks.append(check)

    failed = sorted(check["id"] for check in final_checks if check.get("status") == "fail")
    return_to = str(model_payload.get("return_to") or "")
    if failed and return_to not in spec.return_to:
        return_to = spec.return_to[0] if spec.return_to else ""
        overrides.append(f"return_to: выставлен {return_to!r} (модель не дала допустимый)")
    merged: dict[str, Any] = {
        "gate": gate_name,
        "status": "failed" if failed else "passed",
        "checks": final_checks,
        "missing": failed,
        "return_to": return_to if failed else "",
    }
    return merged, validate_gate_payload(merged, gate_name), overrides


def detect_evidence_contradictions(payload: Any) -> list[str]:
    """Найти провалы, где `evidence` цитирует подтверждение.

    Формальный контракт такое пропускает (`fail` с непустым evidence), но это
    следствие ложного провала: цитата подтверждает пункт, а статус — `fail`.

    Args:
        payload: Вердикт гейта (после слияния).

    Returns:
        Список проблем (пусто — противоречий нет).
    """
    if not isinstance(payload, dict):
        return []
    checks = payload.get("checks")
    if not isinstance(checks, list):
        return []
    problems: list[str] = []
    for raw_check in checks:
        if not isinstance(raw_check, dict):
            continue
        if str(raw_check.get("status") or "") != "fail":
            continue
        evidence = str(raw_check.get("evidence") or "")
        if not evidence or _NEGATION_RE.search(evidence):
            continue
        if _CONFIRM_RE.search(evidence):
            item_id = str(raw_check.get("id") or "?")
            problems.append(
                f"{item_id}: evidence цитирует подтверждение, но статус fail — перепроверить"
            )
    return problems


def run_gate(
    gate_name: str,
    artifacts: str | Mapping[str, str],
    call_model: Callable[[str], str],
    machine_verdicts: Mapping[str, tuple[str, str]] | None = None,
    root: Path | None = None,
    max_repairs: int = 1,
) -> GateRunResult:
    """Вызвать гейт, при нарушении контракта — ремонт, затем слить вердикты.

    Args:
        gate_name: Имя гейта.
        artifacts: Артефакты прогона (отображение «файл → содержимое» или строка).
        call_model: Транспорт модели `prompt -> сырой ответ` (инъекция: модуль
            не тянет Ollama и тестируется без живой модели).
        machine_verdicts: Вердикты кода «id → (status, reason)» из `check_run`.
        root: Корень репозитория.
        max_repairs: Сколько ремонтных повторов (по умолчанию один).

    Returns:
        Итог гейта: слитый вердикт, проблемы контракта и детектора, расхождения.
    """
    base = root or REPO_ROOT
    role_prompt = (base / "prompts" / "roles" / "gate-reviewer.md").read_text(
        encoding="utf-8"
    )
    submission = render_gate_submission(gate_name, artifacts, base)
    base_prompt = f"{role_prompt}\n\n{submission}"

    raw_responses: list[str] = []
    payload: dict[str, Any] | None = None
    problems: list[str] = []
    attempts = 0
    for attempt in range(max_repairs + 1):
        attempts = attempt + 1
        prompt = base_prompt if attempt == 0 else base_prompt + GATE_REPAIR_SUFFIX
        text = call_model(prompt)
        raw_responses.append(text)
        payload = _loads_payload(text)
        if payload is None:
            problems = ["ответ гейта — не JSON-объект"]
            continue
        problems = validate_gate_payload(payload, gate_name)
        if not problems:
            break

    if payload is None or problems:
        # Ошибка контракта видна как проблема, а не как тихий пропуск.
        return GateRunResult(gate_name, payload, problems, [], attempts, raw_responses)

    merged, merge_problems, overrides = merge_verdicts(
        gate_name, payload, machine_verdicts, base
    )
    if merged is None:
        return GateRunResult(
            gate_name, None, merge_problems, overrides, attempts, raw_responses
        )
    contradictions = detect_evidence_contradictions(merged)
    return GateRunResult(
        gate_name,
        merged,
        merge_problems + contradictions,
        overrides,
        attempts,
        raw_responses,
    )
