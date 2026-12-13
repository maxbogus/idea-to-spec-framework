"""Подача гейта: разделитель файлов, факты о прогоне, инструкция — E2E-GATES-0.4.

Зачем. Подача — второй источник ложных провалов: модель искала fact-check в
`fact-check.md` (такого файла нет) и не находила его в `validation-report.md`,
где он есть. Измерено (20/21 по контракту против 13/21 без подачи). Здесь
фиксируется, что:

- `prompts/gate-input.yaml` — tracked-источник правды подачи;
- артефакты передаются сырыми, разделены строкой `=== ФАЙЛ: имя ===`, без
  выжимки (выжимка теряет прозу и удваивает ложные провалы);
- факты о прогоне и инструкция доходят до модели;
- вызов роли `gate-reviewer` (promptfoo-трансформ) использует эту подачу,
  а прочие роли не затрагиваются.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from idea_to_spec.gate_checklists import (
    GATE_INPUT_YAML,
    load_gate_input_config,
    render_gate_submission,
)
from idea_to_spec.paths import EVAL_CASES_FILE, REPO_ROOT


def _cases() -> list[dict[str, Any]]:
    """Контракты eval-кейсов (распакованные)."""
    cases: list[dict[str, Any]] = []
    for line in EVAL_CASES_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cases.append(json.loads(json.loads(line)["vars"]["contract"]))
    return cases


def _case(role: str) -> dict[str, Any]:
    """Первый кейс нужной роли."""
    for case in _cases():
        if case.get("role") == role:
            return case
    raise AssertionError(f"нет кейса роли {role!r}")


def _transform() -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Функция трансформа promptfoo."""
    import sys

    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from promptfoo_transform import transform_vars

    return transform_vars


def test_gate_input_yaml_is_tracked_source() -> None:
    """Конфиг подачи существует и объявляет разделитель, факты и инструкцию."""
    assert (REPO_ROOT / GATE_INPUT_YAML).is_file()
    config = load_gate_input_config(REPO_ROOT)
    assert "{name}" in config.file_separator
    assert config.facts_lines, "нет фактов о прогоне"
    assert config.instruction_lines, "нет инструкции"


def test_submission_separates_files_and_keeps_checklist() -> None:
    """Файлы разделены, содержимое сохранено, чеклист идёт до артефактов."""
    submission = render_gate_submission(
        "BA-gate", {"brief.md": "текст A", "jtbd.md": "текст B"}
    )
    assert submission.startswith("ГЕЙТ: BA-gate")
    assert "=== ФАЙЛ: brief.md ===" in submission
    assert "=== ФАЙЛ: jtbd.md ===" in submission
    assert "текст A" in submission
    assert "текст B" in submission
    assert "BA-01" in submission, "чеклист должен приходить во входе"
    assert submission.index("ЧЕКЛИСТ") < submission.index("АРТЕФАКТЫ")


def test_submission_has_facts_and_instruction() -> None:
    """Факты о прогоне и инструкция попадают в подачу дословно."""
    submission = render_gate_submission("Spec-gate", "артефакты")
    config = load_gate_input_config(REPO_ROOT)
    assert f"{config.facts_title}:" in submission
    assert f"{config.instruction_title}:" in submission
    for line in config.facts_lines + config.instruction_lines:
        assert line in submission, line


def test_submission_does_not_summarize() -> None:
    """Сырой артефакт проходит дословно: выжимки нет."""
    long_text = (
        "раздел «Ограничения»\n"
        + "\n".join(f"строка {index}" for index in range(50))
        + "\nконец"
    )
    submission = render_gate_submission("BA-gate", {"brief.md": long_text})
    assert long_text in submission


def test_single_string_uses_single_artifact_name() -> None:
    """Одна строка артефактов получает имя единственного артефакта."""
    config = load_gate_input_config(REPO_ROOT)
    submission = render_gate_submission("BA-gate", "сырой текст")
    assert f"=== ФАЙЛ: {config.single_artifact_name} ===" in submission
    assert "сырой текст" in submission


def test_transform_gate_uses_full_submission() -> None:
    """Вызов gate-reviewer получает полную подачу и сохраняет вход дословно."""
    case = _case("gate-reviewer")
    transform = _transform()
    produced = transform({"id": case["id"], "contract": json.dumps(case, ensure_ascii=False)})
    delivered = str(produced["input"])
    assert delivered.startswith(f"ГЕЙТ: {case['gate']}")
    assert case["input"] in delivered, "сырой вход артефактов должен сохраниться"
    assert "ФАКТЫ О ПРОГОНЕ" in delivered
    assert "ИНСТРУКЦИЯ" in delivered
    assert "=== ФАЙЛ:" in delivered
    assert delivered.index("ЧЕКЛИСТ") < delivered.index("АРТЕФАКТЫ")


def test_transform_non_gate_role_is_unaffected() -> None:
    """Прочие роли получают вход без изменений (подача — только для гейта)."""
    case = _case("product-manager")
    transform = _transform()
    produced = transform({"id": case["id"], "contract": json.dumps(case, ensure_ascii=False)})
    assert produced["input"] == case["input"]
