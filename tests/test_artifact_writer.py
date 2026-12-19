"""Контракты сборщика артефактов (`scripts/idea_to_spec/artifact_writer.py`).

Зачем. Сборщик — то место, где ответ роли становится файлом прогона. Если он
напишет колонки не те или разложит значения не по тем путям, `check_run`
провалит прогон на формате, а не на содержании, и причина будет неочевидна.

Тесты фиксируют:
- колонки таблицы совпадают с шаблоном (порядок и состав);
- значения берутся из ответа роли по путям контракта;
- форматирование списка и критерия приёмки (BDD) даёт ожидаемый текст;
- персона пишется как `P-1 «Имя»`, а не только имя;
- файл, который уже есть, не перезаписывается;
- сборка детерминирована: два прогона дают одинаковые байты.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from idea_to_spec.artifact_writer import write_run


def _answers() -> dict[str, Any]:
    """Собрать ответы ролей из мок-провайдера.

    Returns:
        Отображение «роль → разобранный ответ».
    """

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from mock_provider import (
        _architect,
        _ba,
        _designer,
        _pm,
        _project_manager,
        _sa,
    )

    return {
        "product-manager": json.loads(_pm()),
        "business-analyst": json.loads(_ba()),
        "system-analyst": json.loads(_sa()),
        "architect": json.loads(_architect()),
        "designer": json.loads(_designer()),
        "project-manager": json.loads(_project_manager()),
    }


def _rows(text: str) -> list[list[str]]:
    """Разобрать markdown-таблицу в строки ячеек.

    Args:
        text: Текст файла.

    Returns:
        Список строк таблиц (каждая — список ячеек).
    """

    rows: list[list[str]] = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows


def _table(text: str) -> list[list[str]]:
    """Взять первую таблицу файла: шапка и первая строка данных.

    Args:
        text: Текст файла.

    Returns:
        Список строк (первая — шапка, вторая — данные).
    """

    rows = _rows(text)
    assert len(rows) >= 3, "в файле нет таблицы с данными"
    return [rows[0], rows[2]]


def test_personas_are_written_from_the_role_answer(tmp_path: Path) -> None:
    """Персоны пишутся в колонки шаблона из ответа Business Analyst."""
    write_run(tmp_path, _answers())

    rows = _table((tmp_path / "personas.md").read_text(encoding="utf-8"))
    header, first = rows[0], rows[1]

    assert header[:3] == ["Персона", "Роль", "Контекст"]
    assert first[0] == "P-1 «Студент»"
    assert first[1] == "Студент: пишет конспекты лекций"
    assert first[2] == "B2C"


def test_jtbd_rows_are_written_from_the_role_answer(tmp_path: Path) -> None:
    """Работы пишутся в колонки шаблона из ответа Business Analyst."""
    write_run(tmp_path, _answers())

    rows = _table((tmp_path / "jtbd.md").read_text(encoding="utf-8"))
    header, first = rows[0], rows[1]

    assert header[0] == "ID"
    assert first[0] == "J-1"
    assert first[1] == "P-1"
    assert first[5] == "функц."


def test_open_questions_registry_is_written(tmp_path: Path) -> None:
    """Реестр вопросов пишется из `open_questions` ответов ролей (F045).

    До реестра рецептов объявленный `recipe: questions` молча пропускался:
    файл оставался шаблонным, и вопросы из ответов ролей никуда не попадали.
    """

    write_run(tmp_path, _answers())

    text = (tmp_path / "open-questions.md").read_text(encoding="utf-8")
    rows = _table(text)
    header, first = rows[0], rows[1]

    assert header == [
        "ID",
        "Тема",
        "Вопрос",
        "Почему блокирует",
        "Кто отвечает",
        "Статус",
        "Закрыт на этапе",
        "Источник ответа",
        "Что обновлено",
        "Переоткрывает",
    ]
    assert first[0] == "Q-1"
    assert first[2], "вопрос должен быть записан из ответа роли"
    assert first[5] in {"открыт", "допущение", "закрыт"}


def test_open_questions_are_deduplicated(tmp_path: Path) -> None:
    """Один и тот же вопрос из двух ролей — одна строка реестра.

    `product-manager` и `business-analyst` спрашивают одно и то же; реестр
    без дедупликации показал бы вопрос дважды, и `check_run` счёл бы это
    повтором темы.
    """

    write_run(tmp_path, _answers())

    text = (tmp_path / "open-questions.md").read_text(encoding="utf-8")
    questions = [row[2] for row in _rows(text)[1:] if len(row) > 2 and row[2]]

    assert len(questions) == len(set(questions)), "вопрос повторяется в реестре"


def test_questions_recipe_is_not_a_noop(tmp_path: Path) -> None:
    """Рецепт `questions` заполняет файл, а не оставляет шаблон."""

    write_run(tmp_path, _answers())

    text = (tmp_path / "open-questions.md").read_text(encoding="utf-8")
    template = (
        Path(__file__).resolve().parent.parent / "templates" / "open-questions.md"
    ).read_text(encoding="utf-8")

    assert text != template, "open-questions.md остался шаблоном"


def test_architect_and_critic_questions_join_the_registry() -> None:
    """D5: вопросы Architect и Critic попадают в реестр (TRUST-0.5).

    До правки реестр собирал только PM/BA/SA: критик возвращал находки с
    новыми вопросами, а диалог не видел, что уже спрошено.
    """
    from idea_to_spec.artifact_writer import _question_rows

    rows = _question_rows(
        {
            "architect": {"open_questions": ["Какая нагрузка на чтение в пике?"]},
            "critic": {"open_questions": ["Чем подтверждена метрика успеха 20%?"]},
        }
    )
    owners = {row["owner"] for row in rows}
    assert "Architect" in owners, owners
    assert "Critic" in owners, owners
    assert all(row["id"].startswith("Q-") for row in rows), "нет ID вопроса"
    assert all(row["topic"] for row in rows), "у вопроса не выведена тема"


def test_brief_is_filled_from_pm_and_ba_answers(tmp_path: Path) -> None:
    """D1: brief.md заполняется из PM (вопрос/цель/ограничения) и BA (контур)."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "brief.md").read_text(encoding="utf-8")
    template = (
        Path(__file__).resolve().parent.parent / "templates" / "brief-template.md"
    ).read_text(encoding="utf-8")

    assert text != template, "brief.md остался шаблоном"
    assert "Пользователю нужно быстро" in text  # problem_statement (PM)
    assert "Доля активных пользователей" in text  # success_metric.name (PM)
    assert "бюджет не указан" in text.lower()  # constraints (PM)
    assert "B2C" in text  # contour (BA)


def test_business_requirements_as_is_and_to_be_are_filled(tmp_path: Path) -> None:
    """D1: §AS-IS и §TO-BE business-requirements.md заполняются из ответа BA."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "business-requirements.md").read_text(encoding="utf-8")
    assert "заметки в мессенджере" in text  # as_is (BA)
    assert "приложение с синхронизацией" in text  # to_be (BA)


def test_functional_requirements_keep_all_columns(tmp_path: Path) -> None:
    """Функциональные требования пишутся во все колонки шаблона."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "functional-requirements.md").read_text(encoding="utf-8")
    rows = _table(text)
    header, first = rows[0], rows[1]

    assert header == [
        "ID",
        "Требование",
        "Источник",
        "Приоритет",
        "Статус",
        "Владелец",
        "Риск",
        "Compliance",
        "Версия",
        "Критерий приёмки (BDD)",
        "Негативный сценарий (BDD)",
    ]
    assert first[0] == "FR-1"
    assert first[2] == "BR-1"
    assert first[3] == "P0"
    assert first[5] == "владелец продукта"
    assert first[6] == "low"
    assert first[7] == "GDPR Art.6"


def test_acceptance_criteria_are_rendered_as_bdd(tmp_path: Path) -> None:
    """Критерий приёмки собирается из id и Given/When/Then."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "functional-requirements.md").read_text(encoding="utf-8")
    first = _table(text)[1]
    criteria = first[9]

    assert criteria.startswith("AC-1. Given ")
    assert "When он вводит текст заметки и сохраняет" in criteria
    assert "Then заметка сохранена и видна в списке" in criteria


def test_negative_scenario_is_written(tmp_path: Path) -> None:
    """Негативный сценарий — обязательная колонка, а не пустышка."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "functional-requirements.md").read_text(encoding="utf-8")
    negative = _table(text)[1][10]

    assert "AC-2" in negative
    assert "Then" in negative


def test_nonfunctional_requirements_carry_measure_and_method(tmp_path: Path) -> None:
    """У NFR есть мера и метод проверки — без них прогон не проходит гейт."""
    write_run(tmp_path, _answers())

    rows = _table((tmp_path / "nonfunctional-requirements.md").read_text(encoding="utf-8"))
    header, first = rows[0], rows[1]

    assert header == ["ID", "Категория", "Требование", "Мера / Порог", "Метод проверки"]
    assert first[0] == "NFR-1"
    assert first[3]
    assert first[4]


def test_use_case_lists_are_joined(tmp_path: Path) -> None:
    """Списки в ячейке склеиваются через точку с запятой."""
    write_run(tmp_path, _answers())

    first = _table((tmp_path / "use-cases.md").read_text(encoding="utf-8"))[1]

    assert first[0] == "UC-1"
    assert first[1] == "P-1"
    assert ";" in first[4]


def test_plan_is_copied_verbatim(tmp_path: Path) -> None:
    """План Project Manager копируется как есть — он уже в формате `plan.json`."""
    write_run(tmp_path, _answers())

    plan = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    assert plan["tasks"][0]["id"] == "T-1"
    assert plan["planning"]["wbs"][0]["id"] == "WBS-1"


def test_existing_file_is_not_overwritten(tmp_path: Path) -> None:
    """Существующий артефакт не перезаписывается — как в scaffold."""
    (tmp_path / "personas.md").write_text("# Персоны\n\nсвоё\n", encoding="utf-8")

    write_run(tmp_path, _answers())

    assert "своё" in (tmp_path / "personas.md").read_text(encoding="utf-8")


def test_overwrite_accumulates_answers_across_stages(tmp_path: Path) -> None:
    """`write_run(..., overwrite=True)` обновляет артефакты при накоплении ответов.

    `run_pipeline` вызывает `write_run` после каждого этапа с частичным
    `answers`. На `intake` есть только orchestrator → секционные артефакты
    (`brief.md`, `business-requirements.md`) получают заглушки «нет данных».
    На `business` приходят ответы PM/BA. Без `overwrite=True` файл уже
    отличается от шаблона и `_write_artifact` его не перезаписывает —
    реальные данные ролей теряются (наблюдалось в прогоне auto-007).
    """

    intake = {"orchestrator": {"mode": "auto", "stage": "intake"}}
    write_run(tmp_path, intake, overwrite=True)

    answers = _answers()
    write_run(tmp_path, answers, overwrite=True)

    brief = (tmp_path / "brief.md").read_text(encoding="utf-8")
    business = (tmp_path / "business-requirements.md").read_text(encoding="utf-8")

    assert "Пользователю нужно быстро" in brief  # problem_statement (PM)
    assert "B2C" in brief  # contour (BA)
    assert "заметки в мессенджере" in business  # as_is (BA)
    assert "приложение с синхронизацией" in business  # to_be (BA)


def test_business_requirements_personas_and_contour_are_filled(tmp_path: Path) -> None:
    """BA-03: «Персоны» и «Контур» в business-requirements.md — из ответа BA."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "business-requirements.md").read_text(encoding="utf-8")

    assert "P-1 «Студент»" in text
    assert "B2C" in text
    assert "B2C / B2B / B2G, география, локализация, платежи." not in text


def test_jtbd_links_to_success_metric(tmp_path: Path) -> None:
    """BA-05: jtbd.md выводит связь JTBD с метрикой успеха (`success_metric`)."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "jtbd.md").read_text(encoding="utf-8")

    assert "Связь с метрикой успеха" in text
    assert "заметка создаётся за ≤ 30 секунд" in text


def test_data_section_uses_residency_retention_encryption(tmp_path: Path) -> None:
    """§6 spec.md: data residency, срок хранения и шифрование — из ответа SA."""
    answers = _answers()
    answers["system-analyst"].update(
        {
            "data": ["ПДн: ФИО, e-mail; внутренние: заказы"],
            "data_residency": "данные хранятся на территории РФ",
            "data_retention": "ПДн — 12 месяцев после удаления аккаунта",
            "data_encryption": "TLS 1.2+ при передаче, шифрование при хранении",
        }
    )
    write_run(tmp_path, answers)

    text = (tmp_path / "spec.md").read_text(encoding="utf-8")
    assert "данные хранятся на территории РФ" in text
    assert "ПДн — 12 месяцев после удаления аккаунта" in text
    assert "TLS 1.2+ при передаче, шифрование при хранении" in text


def test_validation_report_and_hallucination_log_from_subagents(tmp_path: Path) -> None:
    """Ответы fact-check и critic пишутся в validation-report.md и hallucination-log.md."""
    answers = _answers()
    answers["fact-check"] = {
        "prompt_hash": "x",
        "name": "fact-check",
        "role": "fact-check",
        "inputs": {"claims": ["Отклик 300 мс"], "source_id": "S-001"},
        "outputs": {
            "findings": [
                {
                    "claim": "Отклик 300 мс",
                    "artifact": "NFR-1",
                    "status": "допущение",
                    "source": "",
                    "reason": "Источник не задан",
                }
            ]
        },
    }
    answers["critic"] = {
        "prompt_hash": "x",
        "findings": [
            {
                "where": "FR-1 / NFR-1",
                "status": "противоречие",
                "why": "порог 2 и 5 секунд",
                "fix": "согласовать порог",
                "severity": "major",
            }
        ],
        "verdict": {"status": "return_to_system", "reason": "противоречие"},
        "open_questions": [],
    }
    write_run(tmp_path, answers)

    report = (tmp_path / "validation-report.md").read_text(encoding="utf-8")
    assert "Отклик 300 мс" in report
    assert "FR-1 / NFR-1" in report
    assert "согласовать порог" in report

    log = (tmp_path / "hallucination-log.md").read_text(encoding="utf-8")
    assert "Отклик 300 мс" in log


def test_business_requirements_privacy_impact_from_ba(tmp_path: Path) -> None:
    """§«Privacy & Compliance Impact» заполняется из `scope.privacy_impact` BA."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "business-requirements.md").read_text(encoding="utf-8")
    assert "GDPR" in text
    assert "текст заметок пользователя — риск ограничен" in text
    assert "Обрабатываются ли ПДн? (Да / Нет)" not in text


def test_output_is_deterministic(tmp_path: Path) -> None:
    """Два прогона дают одинаковые байты — иначе детерминизм не измерить."""
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    answers = _answers()

    write_run(first, answers)
    write_run(second, answers)

    for name in ("personas.md", "jtbd.md", "functional-requirements.md", "plan.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_risk_score_is_computed(tmp_path: Path) -> None:
    """Риск = Likelihood × Impact: колонка не остаётся пустой."""
    write_run(tmp_path, _answers())

    rows = _table((tmp_path / "risk-register.md").read_text(encoding="utf-8"))
    header, first = rows[0], rows[1]

    assert header[4] == "Risk"
    assert first[4]


def test_spec_integrations_and_components_are_filled(tmp_path: Path) -> None:
    """§5 (интеграции) и §9 (C4/DFD) собираются из ответов ролей (TRUST-0.3)."""
    write_run(tmp_path, _answers())

    spec = (tmp_path / "spec.md").read_text(encoding="utf-8")

    # §5 — из system-analyst.integrations и architect.integrations.
    assert "## 5. Интеграции" in spec
    assert "сервис синхронизации" in spec  # System Analyst
    assert "Sync Service" in spec  # цель интеграции Architect
    assert "REST/JSON" in spec
    # §9 — из architect.components (C4 + DFD).
    assert "## 9. Архитектура и процессы" in spec
    assert "Notes API" in spec
    # шаблонный плейсхолдер не остался
    assert "Presentation — ..." not in spec


def test_cjm_is_written_from_designer(tmp_path: Path) -> None:
    """cjm.md собирается из ответа Designer — этапы, touchpoint, боль, доступность (TRUST-0.4)."""
    write_run(tmp_path, _answers())

    text = (tmp_path / "cjm.md").read_text(encoding="utf-8")

    assert "Осознание" in text  # этап из cjm.stages
    assert "поиск приложения" in text  # touchpoint
    assert "нет доверия" in text  # боль
    assert "WCAG AA" in text  # доступность
    assert "ru, en" in text  # локализация

