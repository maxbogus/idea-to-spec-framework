"""Машинные вердикты гейта по 17 пунктам — E2E-GATES-0.3.

Зачем. 17 из 34 пунктов чеклиста проверяет код, а не модель
(`prompts/gate-checklists.yaml`, `machine: true`). Здесь фиксируется, что:

- `machine_gate_verdicts` даёт вердикт по каждому машинному id и называет
  провал его id (а не свободной фразой);
- правила переиспользуют существующие `_check_*` (границы 0.3: одна проверка,
  не две) — поэтому вердикт нельзя выдумать;
- SP-08 отличает риск требования (колонка «Риск» `functional-requirements.md`)
  от реестра рисков; SP-05/SP-06 судят о субагентах по разделам
  `validation-report.md`, а не по несуществующим файлам;
- `check_run` называет проваленный машинный пункт по id **только когда прогон
  заявляет вердикт гейта** (раздел «Гейты») — иначе эталон без гейта краснел бы
  за пробел, который ловит сам гейт. Слияние в чек-лист — задача 0.5.

Паттерн фикстур — как в `test_run_checks.py`: минимальный прогон во временном
каталоге, проверяется только целевой пункт.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from check_run import (
    MACHINE_ITEMS,
    MACHINE_NA_ALLOWED,
    check_run,
    machine_gate_verdicts,
)
from idea_to_spec.gate_checklists import gate_spec, load_gates
from idea_to_spec.paths import REPO_ROOT


def _run(tmp_path: Path, files: dict[str, str], sub: str = "run") -> Path:
    """Создать прогон с заданными файлами."""
    run = tmp_path / sub
    run.mkdir()
    for name, text in files.items():
        (run / name).write_text(text, encoding="utf-8")
    return run


def _status(run: Path, item_id: str) -> str:
    """Вердикт по одному пункту."""
    return machine_gate_verdicts(run)[item_id][0]


def test_machine_items_match_yaml_split() -> None:
    """17 машинных id совпадают с `machine: true` в YAML (сторож 0.2↔0.3)."""
    yaml_machine = {
        item.id
        for spec in load_gates(REPO_ROOT).values()
        for item in spec.items
        if item.machine
    }
    assert yaml_machine == set(MACHINE_ITEMS)
    assert len(MACHINE_ITEMS) == 17


def test_na_only_for_allowed(tmp_path: Path) -> None:
    """`na` выставляется только для пунктов из `MACHINE_NA_ALLOWED`."""
    run = _run(tmp_path, {})
    for item_id, (status, _reason) in machine_gate_verdicts(run).items():
        if status == "na":
            assert item_id in MACHINE_NA_ALLOWED, item_id


def test_ba04_pass_and_fail(tmp_path: Path) -> None:
    """J→P связь: валидная пара — pass, битая ссылка и пустой файл — fail."""
    good = _run(
        tmp_path,
        {
            "personas.md": "| ID | Персона |\n|---|---|\n| P-1 | клиент |\n",
            "jtbd.md": "| ID | Работа | Персона |\n|---|---|---|\n| J-1 | работа | P-1 |\n",
        },
        sub="good",
    )
    assert _status(good, "BA-04") == "pass"

    broken = _run(
        tmp_path,
        {
            "personas.md": "| ID | Персона |\n|---|---|\n| P-1 | клиент |\n",
            "jtbd.md": "| ID | Работа | Персона |\n|---|---|---|\n| J-1 | работа | P-9 |\n",
        },
        sub="broken",
    )
    assert _status(broken, "BA-04") == "fail"

    empty = _run(tmp_path, {"jtbd.md": "\n"}, sub="empty")
    assert _status(empty, "BA-04") == "fail"


def test_ba02_success_metric_measurable(tmp_path: Path) -> None:
    """BA-02: метрика успеха с числовой целью — pass; без цели — fail; легаси — pass."""
    measurable = _run(
        tmp_path,
        {"brief.md": "## Цель\n\n**Метрика успеха:** доля клиентов; цель: 80%\n"},
        sub="measurable",
    )
    assert _status(measurable, "BA-02") == "pass"

    no_target = _run(
        tmp_path,
        {"brief.md": "## Цель\n\n**Метрика успеха:** нет данных\n"},
        sub="no_target",
    )
    assert _status(no_target, "BA-02") == "fail"

    legacy = _run(
        tmp_path,
        {"brief.md": "## Цель\n\nПринять решение о приоритетах.\n"},
        sub="legacy",
    )
    assert _status(legacy, "BA-02") == "pass"


def test_ba05_jtbd_links_success_metric(tmp_path: Path) -> None:
    """BA-05: колонка метрики заполнена — pass; пустая — fail; легаси — pass."""
    filled = _run(
        tmp_path,
        {
            "jtbd.md": (
                "| ID | Персона | Связь с метрикой успеха |\n"
                "|---|---|---|\n"
                "| J-1 | P-1 | доля клиентов; цель 80% |\n"
            )
        },
        sub="filled",
    )
    assert _status(filled, "BA-05") == "pass"

    empty = _run(
        tmp_path,
        {
            "jtbd.md": (
                "| ID | Персона | Связь с метрикой успеха |\n"
                "|---|---|---|\n"
                "| J-1 | P-1 |  |\n"
            )
        },
        sub="empty",
    )
    assert _status(empty, "BA-05") == "fail"

    legacy = _run(
        tmp_path,
        {"jtbd.md": "| ID | Работа | Персона |\n|---|---|---|\n| J-1 | работа | P-1 |\n"},
        sub="legacy",
    )
    assert _status(legacy, "BA-05") == "pass"


def test_ba09_pass_and_fail(tmp_path: Path) -> None:
    """Заполненная строка вопроса — pass, пустая заглушка — fail."""
    filled = _run(
        tmp_path,
        {"open-questions.md": "| ID | Вопрос |\n|---|---|\n| Q-1 | Кто клиент? |\n"},
        sub="filled",
    )
    assert _status(filled, "BA-09") == "pass"

    placeholder = _run(
        tmp_path,
        {"open-questions.md": "| ID | Вопрос |\n|---|---|\n| Q-1 |  |\n"},
        sub="placeholder",
    )
    assert _status(placeholder, "BA-09") == "fail"


def test_sa01_use_cases_described(tmp_path: Path) -> None:
    """SA-01: заполненный UC-* — pass; шаблонная строка — fail; заголовок — pass."""
    filled = _run(
        tmp_path,
        {"use-cases.md": "| ID | Актор | Цель |\n|---|---|---|\n| UC-1 | P-1 | отчёт |\n"},
        sub="filled",
    )
    assert _status(filled, "SA-01") == "pass"

    template = _run(
        tmp_path,
        {"use-cases.md": "| ID | Актор | Цель |\n|---|---|---|\n| UC-1 |  |  |\n"},
        sub="template",
    )
    assert _status(template, "SA-01") == "fail"

    heading = _run(
        tmp_path,
        {"use-cases.md": "## UC-1: Инициация\n\n**Актор**: P-1\n"},
        sub="heading",
    )
    assert _status(heading, "SA-01") == "pass"


def test_sa02_pass_and_fail(tmp_path: Path) -> None:
    """Есть FR-* — pass; нет таблицы FR — fail."""
    assert _status(_run(tmp_path, {}, sub="none"), "SA-02") == "fail"
    fr = _run(
        tmp_path,
        {
            "functional-requirements.md": "| ID | Требование | Источник |\n"
            "|---|---|---|\n| FR-1 | x | BR-1 |\n"
        },
        sub="fr",
    )
    assert _status(fr, "SA-02") == "pass"


def test_sa06_pass_and_fail(tmp_path: Path) -> None:
    """BDD-колонка: Given/When/Then — pass, голый AC — fail, легаси-колонка — pass."""
    bdd_bad = _run(
        tmp_path,
        {
            "functional-requirements.md": (
                "| ID | Требование | Источник | Приоритет | Критерий приёмки (BDD) |\n"
                "|---|---|---|---|---|\n"
                "| FR-1 | x | BR-1 | P0 | AC-1 |\n"
            )
        },
        sub="bad",
    )
    assert _status(bdd_bad, "SA-06") == "fail"

    bdd_ok = _run(
        tmp_path,
        {
            "functional-requirements.md": (
                "| ID | Требование | Источник | Приоритет | Критерий приёмки (BDD) |\n"
                "|---|---|---|---|---|\n"
                "| FR-1 | x | BR-1 | P0 | AC-1. Given a, When b, Then c |\n"
            )
        },
        sub="ok",
    )
    assert _status(bdd_ok, "SA-06") == "pass"

    legacy = _run(
        tmp_path,
        {
            "functional-requirements.md": (
                "| ID | Требование | Источник | Приоритет | Критерий приёмки |\n"
                "|---|---|---|---|---|\n"
                "| FR-1 | x | BR-1 | P0 | AC-1 |\n"
            )
        },
        sub="legacy",
    )
    assert _status(legacy, "SA-06") == "pass"


FR_LOW = "| ID | Требование | Источник | Риск |\n|---|---|---|---|\n| FR-1 | x | BR-1 | low |\n"
FR_HIGH = "| ID | Требование | Источник | Риск |\n|---|---|---|---|\n| FR-1 | x | BR-1 | high |\n"


@pytest.mark.parametrize("item_id", ["SA-07", "SP-08"])
def test_threat_model_na_pass_fail(tmp_path: Path, item_id: str) -> None:
    """Нет высокого риска — na; риск + STRIDE — pass; риск без модели — fail."""
    no_risk = _run(tmp_path, {"functional-requirements.md": FR_LOW}, sub=f"{item_id}-na")
    assert _status(no_risk, item_id) == "na"

    with_model = _run(
        tmp_path,
        {"functional-requirements.md": FR_HIGH, "spec.md": "Модель угроз: STRIDE\n"},
        sub=f"{item_id}-ok",
    )
    assert _status(with_model, item_id) == "pass"

    without_model = _run(
        tmp_path,
        {"functional-requirements.md": FR_HIGH, "spec.md": "## 6. Данные\n\n- нет\n"},
        sub=f"{item_id}-fail",
    )
    assert _status(without_model, item_id) == "fail"


def test_sa09_pass_and_fail(tmp_path: Path) -> None:
    """Пустая мера — fail; заполненная — pass; нет колонки меры — pass (условно)."""
    empty = _run(
        tmp_path,
        {
            "nonfunctional-requirements.md": (
                "| ID | Категория | Требование | Мера / Порог | Метод проверки |\n"
                "|---|---|---|---|---|\n"
                "| NFR-1 | performance | отклик |  | нагрузочный тест |\n"
            )
        },
        sub="empty",
    )
    assert _status(empty, "SA-09") == "fail"

    filled = _run(
        tmp_path,
        {
            "nonfunctional-requirements.md": (
                "| ID | Категория | Требование | Мера / Порог | Метод проверки |\n"
                "|---|---|---|---|---|\n"
                "| NFR-1 | performance | отклик | p95 <= 300 мс | нагрузочный тест |\n"
            )
        },
        sub="filled",
    )
    assert _status(filled, "SA-09") == "pass"

    legacy = _run(
        tmp_path,
        {
            "nonfunctional-requirements.md": (
                "| ID | Категория | Требование | Как проверяем |\n"
                "|---|---|---|---|\n"
                "| NFR-1 | performance | отклик |  |\n"
            )
        },
        sub="legacy",
    )
    assert _status(legacy, "SA-09") == "pass"


def test_sa10_pass_and_fail(tmp_path: Path) -> None:
    """Пустой негативный сценарий — fail; заполненный — pass."""
    empty = _run(
        tmp_path,
        {
            "functional-requirements.md": (
                "| ID | Требование | Источник | Критерий приёмки (BDD) | Негативный сценарий (BDD) |\n"
                "|---|---|---|---|---|\n"
                "| FR-1 | x | BR-1 | AC-1. Given a, When b, Then c |  |\n"
            )
        },
        sub="empty",
    )
    assert _status(empty, "SA-10") == "fail"

    filled = _run(
        tmp_path,
        {
            "functional-requirements.md": (
                "| ID | Требование | Источник | Критерий приёмки (BDD) | Негативный сценарий (BDD) |\n"
                "|---|---|---|---|---|\n"
                "| FR-1 | x | BR-1 | AC-1. Given a, When b, Then c | "
                "AC-2. Given a, When b fails, Then error |\n"
            )
        },
        sub="filled",
    )
    assert _status(filled, "SA-10") == "pass"


def test_sp02_pass_and_fail(tmp_path: Path) -> None:
    """Полная матрица BR/FR — pass; пустая — fail."""
    complete = _run(
        tmp_path,
        {
            "business-requirements.md": "| ID | Требование | Источник |\n|---|---|---|\n| BR-1 | b | s |\n",
            "functional-requirements.md": "| ID | Требование | Источник |\n|---|---|---|\n| FR-1 | f | BR-1 |\n",
            "traceability-matrix.md": (
                "| Бизнес-цель | Требование |\n|---|---|\n| G-1 | BR-1 |\n| G-1 | FR-1 |\n"
            ),
        },
        sub="complete",
    )
    assert _status(complete, "SP-02") == "pass"

    void = _run(tmp_path, {"traceability-matrix.md": "\n"}, sub="void")
    assert _status(void, "SP-02") == "fail"


def test_sp03_pass_and_fail(tmp_path: Path) -> None:
    """Заполненная строка R-* — pass; шаблонная заглушка — fail."""
    filled = _run(
        tmp_path,
        {
            "risk-register.md": (
                "| ID | Риск | Likelihood | Impact | Risk | Владелец | Мера контроля |\n"
                "|---|---|---|---|---|---|---|\n"
                "| R-1 | Утечка | high | high | high | CTO | шифрование |\n"
            )
        },
        sub="filled",
    )
    assert _status(filled, "SP-03") == "pass"

    template = _run(
        tmp_path,
        {
            "risk-register.md": (
                "| ID | Риск | Likelihood | Impact | Risk | Владелец | Мера контроля |\n"
                "|---|---|---|---|---|---|---|\n"
                "| R-1 |  | low/med/high | low/med/high | low/med/high |  |  |\n"
            )
        },
        sub="template",
    )
    assert _status(template, "SP-03") == "fail"


def test_sp04_pass_and_fail(tmp_path: Path) -> None:
    """Строка с этапом и ролью — pass; отсутствие файла — fail."""
    assert _status(_run(tmp_path, {}, sub="none"), "SP-04") == "fail"
    plan = _run(
        tmp_path,
        {
            "human-oversight-plan.md": (
                "| Этап | Решение | Кто утверждает |\n|---|---|---|\n"
                "| Business analysis | контур | Product Manager + BA |\n"
            )
        },
        sub="plan",
    )
    assert _status(plan, "SP-04") == "pass"


def test_sp05_pass_and_fail(tmp_path: Path) -> None:
    """След fact-check и заполненный лог — pass; без них — fail."""
    assert _status(_run(tmp_path, {}, sub="none"), "SP-05") == "fail"
    run = _run(
        tmp_path,
        {
            "validation-report.md": (
                "# Validation\n\n## Находки\n\n| # | Утверждение | Статус |\n|---|---|---|\n"
                "| 1 | x | подтверждено |\n"
            ),
            "hallucination-log.md": (
                "| # | Утверждение | Тип |\n|---|---|---|\n| 1 | x | число |\n"
            ),
        },
        sub="ok",
    )
    assert _status(run, "SP-05") == "pass"


def test_sp06_pass_and_fail(tmp_path: Path) -> None:
    """Раздел «Противоречия» с данными или «не найдено» — pass; пусто — fail."""
    assert _status(_run(tmp_path, {"validation-report.md": "# V\n"}, sub="none"), "SP-06") == "fail"

    filled = _run(
        tmp_path,
        {
            "validation-report.md": (
                "## Противоречия\n\n| Что с чем | Решение |\n|---|---|\n| a vs b | решили |\n"
            )
        },
        sub="filled",
    )
    assert _status(filled, "SP-06") == "pass"

    none_found = _run(
        tmp_path,
        {
            "validation-report.md": (
                "## Противоречия\n\n| Что с чем | Ось | Решение |\n|---|---|---|\n"
                "| — | — | Противоречий не найдено |\n"
            )
        },
        sub="none_found",
    )
    assert _status(none_found, "SP-06") == "pass"


def test_sp09_pass_and_fail(tmp_path: Path) -> None:
    """ADR с одной альтернативой — fail; с двумя и последствиями — pass."""
    one = _run(
        tmp_path,
        {
            "spec.md": (
                "## 10. ADR\n\n"
                "| ID | Статус | Рассмотренные альтернативы | Последствия |\n"
                "|---|---|---|---|\n"
                "| ADR-1 | proposed | вариант A | следствие |\n"
            )
        },
        sub="one",
    )
    assert _status(one, "SP-09") == "fail"

    two = _run(
        tmp_path,
        {
            "spec.md": (
                "## 10. ADR\n\n"
                "| ID | Статус | Рассмотренные альтернативы | Последствия |\n"
                "|---|---|---|---|\n"
                "| ADR-1 | proposed | вариант A<br>вариант B | следствие |\n"
            )
        },
        sub="two",
    )
    assert _status(two, "SP-09") == "pass"


def test_check_run_reports_machine_discrepancy(tmp_path: Path) -> None:
    """Записан pass, а код говорит fail — расхождение названо по id."""
    spec = gate_spec("Spec-gate", REPO_ROOT)
    checks = [
        {"id": item.id, "status": "pass", "evidence": "подтверждено"} for item in spec.items
    ]
    payload = {
        "gate": "Spec-gate",
        "status": "passed",
        "checks": checks,
        "missing": [],
        "return_to": "",
    }
    report = "# Validation\n\n## Гейты\n\n```json\n" + json.dumps(payload) + "\n```\n"
    run = _run(tmp_path, {"validation-report.md": report})
    problems = check_run(run)
    assert any(
        problem.startswith("SP-03:") and "расхождение" in problem for problem in problems
    ), problems


def test_check_run_skips_machine_items_without_gate_section(tmp_path: Path) -> None:
    """Без раздела «Гейты» машинные провалы в проблемы не попадают."""
    run = _run(tmp_path, {"validation-report.md": "# Validation\n\n## Итог\n"})
    problems = check_run(run)
    assert not any("машинный пункт" in problem for problem in problems), problems


@pytest.mark.parametrize(
    "run_id",
    ["auto-001", "auto-002", "auto-004", "chat-002", "sdd-001"],
)
def test_golden_runs_stay_green(run_id: str) -> None:
    """Эталоны остаются согласованными: check_run зелёный."""
    assert check_run(REPO_ROOT / "output" / run_id) == []
