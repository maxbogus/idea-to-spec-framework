"""Вложенные enum-поля ответов ролей проверяются кодом (WC-13).

Зачем. `role_schema` проверял только верхний уровень ответа: обязательные
поля, типы и однородность массивов. Вложенные словари значений жили лишь в
JSON-примерах промптов и `must_contain`, поэтому чужой словарь проходил молча:
например, `"status": "draft"` в находке критика или статус fact-check
`"требует проверки"` в `business_requirements[].status`. Проверка ловит
невалидное значение по каноническому словарю роли и называет поле и значение —
это диагностика дрейфа, а не ослабление ассертов.

Границы: проверяется только значение, если поле присутствует. Отсутствие
вложенного поля — забота семантических проверок кейса (например,
`fact_check_rejected_with_reason` требует `reason` и `confidence`).
"""

from __future__ import annotations

import json

import pytest

from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.role_schemas import (
    NESTED_ENUMS,
    load_schemas_cached,
    validate_role_payload,
)
from idea_to_spec.semantic_check import run_semantic_check

SCHEMAS = load_schemas_cached(REPO_ROOT)


def _fact_check(status: str, confidence: str = "unknown") -> dict[str, object]:
    """Минимальный ответ fact-check с заданным статусом находки."""
    return {
        "prompt_hash": "x",
        "name": "fact-check",
        "role": "fact-check",
        "inputs": {},
        "outputs": {
            "findings": [
                {
                    "claim": "Выручка выросла на 40%",
                    "artifact": "brief",
                    "status": status,
                    "confidence": confidence,
                    "source": "",
                    "reason": "Источника нет",
                }
            ]
        },
    }


def _critic(status: str) -> dict[str, object]:
    """Минимальный ответ критика с заданным статусом находки."""
    return {
        "prompt_hash": "x",
        "findings": [{"where": "FR-1", "status": status, "why": "w", "confidence": "suspected"}],
        "verdict": {"status": "passed", "reason": "r"},
        "open_questions": [],
    }


def _ba(status: str) -> dict[str, object]:
    """Минимальный ответ business-analyst с заданным статусом требования."""
    return {
        "prompt_hash": "x",
        "personas": [],
        "contour": "B2C",
        "jobs_to_be_done": [],
        "as_is": "a",
        "to_be": "b",
        "business_requirements": [
            {
                "id": "BR-1",
                "text": "t",
                "source": "s",
                "status": status,
                "owner": "business-analyst",
            }
        ],
        "scope": {},
        "acceptance_criteria": [],
        "assumptions": [],
        "open_questions": [],
    }


@pytest.mark.parametrize("status", ["подтверждено", "требует проверки", "нет данных"])
def test_fact_check_accepts_canonical_statuses(status: str) -> None:
    """Канонические статусы fact-check проходят проверку."""
    assert validate_role_payload("fact-check", _fact_check(status), SCHEMAS) == []


def test_fact_check_rejects_foreign_status_draft() -> None:
    """Чужой словарь в статусе находки fact-check — явная диагностика."""
    problems = validate_role_payload("fact-check", _fact_check("draft"), SCHEMAS)
    assert problems, "статус draft должен отвергаться"
    assert any(
        "outputs.findings[].status" in problem and "draft" in problem for problem in problems
    ), problems


def test_fact_check_rejects_foreign_confidence() -> None:
    """Невалидный confidence — проблема с именем поля."""
    problems = validate_role_payload("fact-check", _fact_check("нет данных", "high"), SCHEMAS)
    assert any("confidence" in problem and "high" in problem for problem in problems), problems


@pytest.mark.parametrize(
    "status",
    ["противоречие", "пробел", "слабый AC", "додумано", "избыточная грануляция"],
)
def test_critic_accepts_canonical_statuses(status: str) -> None:
    """Канонические виды находок критика проходят проверку."""
    assert validate_role_payload("critic", _critic(status), SCHEMAS) == []


def test_critic_rejects_foreign_status_draft() -> None:
    """`draft` — чужой словарь для находки критика."""
    problems = validate_role_payload("critic", _critic("draft"), SCHEMAS)
    assert any("findings[].status" in problem and "draft" in problem for problem in problems), (
        problems
    )


@pytest.mark.parametrize("status", ["draft", "approved", "implemented", "verified", "superseded"])
def test_business_requirements_accepts_lifecycle_statuses(status: str) -> None:
    """Жизненный цикл требования BA проходит проверку."""
    assert validate_role_payload("business-analyst", _ba(status), SCHEMAS) == []


def test_business_requirements_rejects_foreign_status() -> None:
    """Статус из чужого словаря (fact-check) в требовании BA — проблема."""
    problems = validate_role_payload("business-analyst", _ba("требует проверки"), SCHEMAS)
    assert any(
        "business_requirements[].status" in problem and "требует проверки" in problem
        for problem in problems
    ), problems


def test_semantic_check_role_schema_reports_nested_enum() -> None:
    """`role_schema` (семантическая проверка) видит невалидный вложенный enum."""
    output = json.dumps(_critic("draft"), ensure_ascii=False)
    problems = run_semantic_check("role_schema", output, "auto", role="critic")
    assert any("findings[].status" in problem and "draft" in problem for problem in problems), (
        problems
    )


def test_nested_enum_values_declared_in_prompts() -> None:
    """Словарь в коде совпадает со значениями, объявленными в промптах ролей."""
    prompts = {
        role: (REPO_ROOT / schema.prompt).read_text(encoding="utf-8")
        for role, schema in SCHEMAS.items()
    }
    assert set(NESTED_ENUMS) <= set(prompts), sorted(set(NESTED_ENUMS) - set(prompts))
    for role, specs in NESTED_ENUMS.items():
        text = prompts[role]
        for spec in specs:
            for value in spec.allowed:
                assert value in text, f"{role}: значение {value!r} не объявлено в промпте"


def test_nested_enum_specs_have_non_empty_dictionaries() -> None:
    """У каждой записи NESTED_ENUMS непустой словарь и путь с именем поля."""
    for role, specs in NESTED_ENUMS.items():
        assert specs, f"{role}: пустой набор вложенных enum"
        for spec in specs:
            assert spec.allowed, f"{role}.{spec.path}: пустой словарь"
            assert spec.path.split(".")[-1], f"{role}: путь без имени поля"
