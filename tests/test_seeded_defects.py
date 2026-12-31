"""Seeded-defects parity: посеянные дефекты покрыты eval-кейсами (ATOM-3.1).

Зачем (донорский приём defects-seeded). Фикстура с намеренными дефектами
требований показывает, что eval-кейсы продолжают их ловить. Parity-проверка
сверяет «посеянные дефекты» с требованиями eval-кейсов критика: если кейс
ослабят (уберут `must_contain`), тест упадёт — дефект перестанет быть покрыт.
"""

from __future__ import annotations

import json
from typing import Any

from idea_to_spec.paths import REPO_ROOT

FIXTURE = REPO_ROOT / "eval" / "fixtures" / "seeded-defects" / "example.md"
CASES = REPO_ROOT / "eval" / "cases" / "roles.jsonl"

#: Дефект → (маркер в фикстуре, must_contain в eval-кейсе критика).
SEEDED = {
    "contradiction": ("2 секунд", "противоречие"),
    "weak_ac": ("работает быстро", "слабый"),
    "invented_number": ("30%", "додумано"),
    "coverage_gap": ("BR-2", "пробел"),
}


def _critic_cases() -> dict[str, dict[str, Any]]:
    """Вернуть eval-кейсы критика по id (распакованный контракт)."""
    cases: dict[str, dict[str, Any]] = {}
    for line in CASES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        contract = json.loads(json.loads(line)["vars"]["contract"])
        if contract.get("role") == "critic":
            cases[str(contract["id"])] = contract
    return cases


def test_fixture_contains_seeded_defects() -> None:
    """Фикстура содержит все посеянные маркеры дефектов."""
    text = FIXTURE.read_text(encoding="utf-8")
    for name, (marker, _) in SEEDED.items():
        assert marker in text, f"фикстура: нет маркера {marker!r} ({name})"


def test_eval_cases_cover_seeded_defects() -> None:
    """Каждый посеянный дефект ловится `must_contain` eval-кейса критика."""
    cases = _critic_cases()
    assert cases, "нет eval-кейсов критика (сценарий CRIT)"
    joined = " ".join(
        " ".join(str(item) for item in case.get("must_contain", [])) for case in cases.values()
    ).lower()
    for name, (_, expected) in SEEDED.items():
        assert expected.lower() in joined, (
            f"eval не ловит дефект {name}: нет «{expected}» в must_contain CRIT"
        )


def test_fixture_and_eval_inputs_are_in_parity() -> None:
    """Маркеры дефектов фикстуры есть во входах CRIT-кейсов (parity)."""
    inputs = " ".join(str(case.get("input", "")) for case in _critic_cases().values())
    for name, (marker, _) in SEEDED.items():
        assert marker in inputs, f"вход CRIT не содержит маркер {marker!r} ({name})"
