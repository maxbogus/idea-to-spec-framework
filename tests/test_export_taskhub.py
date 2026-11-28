"""Контракт экспорта прогона в бэклог TaskHub (`itsf_taskhub`).

Проверяется то, на что опирается импортёр TaskHub: префиксы id, `type`,
`parent`, `relates_to`, `meta`, acceptance criteria и детерминизм вывода.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

import itsf_taskhub
from itsf_taskhub import ExportError, export_taskhub, plan_problems

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "output" / "auto-001"
ARTIFACTS = (
    "business-requirements.md",
    "functional-requirements.md",
    "nonfunctional-requirements.md",
    "use-cases.md",
    "traceability-matrix.md",
)

PLAN: dict[str, Any] = {
    "tasks": [
        {
            "id": "T-1",
            "wbs_ref": "WBS-1.1",
            "requirement_refs": ["FR-1", "BR-1"],
            "title": "API заметок",
            "estimate_hours": 16,
            "story_points": 5,
            "depends_on": [],
            "is_critical_path": True,
            "buffer_percent": 20,
            "owner": "tech lead",
            "status": "todo",
            "dor": {"passed": True, "missing": []},
            "dod": ["unit tests", "code review"],
        },
        {
            "id": "T-2",
            "wbs_ref": "WBS-1.1",
            "requirement_refs": ["FR-2"],
            "title": "UI редактора",
            "estimate_hours": 8,
            "depends_on": ["T-1"],
            "status": "todo",
        },
    ],
    "planning": {
        "wbs": [
            {"id": "WBS-1", "name": "Реализация", "level": 1, "parent": None},
            {"id": "WBS-1.1", "name": "API", "level": 2, "parent": "WBS-1"},
        ],
        "critical_path": ["T-1"],
    },
}


def _frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    block = text.split("---", 2)[1]
    data = yaml.safe_load(block)
    assert isinstance(data, dict)
    return data


def _run_copy(tmp_path: Path, plan: dict[str, Any] | None = None) -> Path:
    run = tmp_path / "auto-009"
    run.mkdir()
    for name in ARTIFACTS:
        shutil.copy2(RUN / name, run / name)
    if plan is not None:
        (run / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return run


def test_export_requirements_only(tmp_path: Path) -> None:
    """Без плана экспортируются требования — и об этом сказано в отчёте."""
    report = export_taskhub(RUN, dest=tmp_path, run_id="test-run")

    assert report.requirements >= 15
    assert report.tasks == 0
    assert any("plan.json" in warning for warning in report.warnings)
    for name in ("BR-1.md", "FR-1.md", "NFR-1.md", "UC-1.md"):
        assert name in report.files
        assert (tmp_path / name).is_file()

    fr = _frontmatter(tmp_path / "FR-1.md")
    assert fr["id"] == "itsf:test-run:FR-1"
    assert fr["type"] == "requirement"
    assert fr["parent"] == "itsf:test-run:BR-1"
    assert fr["priority"] == "P0"
    assert fr["meta"]["requirement_kind"] == "FR"
    assert fr["meta"]["requirement_status"] == "draft"
    assert fr["meta"]["requirement_text"]
    assert fr["meta"]["acceptance_criteria_refs"] == ["AC-1"]
    assert fr["tags"] == ["itsf", "test-run"]
    assert fr["acceptance_criteria"][0].startswith("AC-1:")

    br = _frontmatter(tmp_path / "BR-1.md")
    assert br["type"] == "requirement"
    assert "parent" not in br


def test_export_with_plan_links_tasks_and_wbs(tmp_path: Path) -> None:
    """План даёт WBS-контейнеры и задачи со связями на требования."""
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"

    report = export_taskhub(run, dest=dest)

    assert report.tasks == 2
    assert report.containers == 2
    wbs = _frontmatter(dest / "WBS-1.1.md")
    assert wbs["type"] == "epic"
    assert wbs["parent"] == "itsf:auto-009:WBS-1"

    task = _frontmatter(dest / "T-1.md")
    assert task["id"] == "itsf:auto-009:T-1"
    assert task["type"] == "task"
    assert task["parent"] == "itsf:auto-009:WBS-1.1"
    assert task["effort"] == 16
    assert task["unit"] == "hours"
    assert task["priority"] == "P0"  # строже всех закрываемых требований
    assert task["relates_to"] == ["itsf:auto-009:FR-1", "itsf:auto-009:BR-1"]
    assert task["acceptance_criteria"] == ["unit tests", "code review"]
    assert task["meta"]["requirement_refs"] == ["FR-1", "BR-1"]
    assert task["meta"]["story_points"] == 5
    assert task["meta"]["is_critical_path"] is True

    second = _frontmatter(dest / "T-2.md")
    assert second["depends_on"] == ["itsf:auto-009:T-1"]


def test_unknown_requirement_ref_is_reported(tmp_path: Path) -> None:
    """Ссылка на несуществующее требование — предупреждение, а не немая связь."""
    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["requirement_refs"] = ["FR-99", "FR-1"]
    run = _run_copy(tmp_path, plan)

    report = export_taskhub(run, dest=tmp_path / "dest")

    assert any("FR-99" in warning for warning in report.warnings)
    task = _frontmatter(tmp_path / "dest" / "T-1.md")
    assert task["relates_to"] == ["itsf:auto-009:FR-1"]
    assert task["meta"]["requirement_refs"] == ["FR-99", "FR-1"]


def test_output_is_deterministic(tmp_path: Path) -> None:
    """Повторный экспорт даёт те же байты: прогоны сравнимы между собой."""
    run = _run_copy(tmp_path, PLAN)
    first = tmp_path / "first"
    second = tmp_path / "second"

    export_taskhub(run, dest=first)
    export_taskhub(run, dest=second)

    names = sorted(path.name for path in first.glob("*.md"))
    assert names == sorted(path.name for path in second.glob("*.md"))
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"

    report = export_taskhub(run, dest=dest, dry_run=True)

    assert report.files
    assert not dest.exists()


def test_missing_run_raises(tmp_path: Path) -> None:
    with pytest.raises(ExportError):
        export_taskhub(tmp_path / "absent", dest=tmp_path / "dest")


def test_broken_plan_raises(tmp_path: Path) -> None:
    run = _run_copy(tmp_path)
    (run / "plan.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(ExportError):
        export_taskhub(run, dest=tmp_path / "dest")


def test_title_is_bounded() -> None:
    title = itsf_taskhub._title("FR-9", "x" * 500)
    assert len(title) <= itsf_taskhub.MAX_TITLE
    assert title.startswith("FR-9:")


def test_plan_problems_accepts_a_consistent_plan() -> None:
    """Согласованный план не даёт проблем — иначе гейт бесполезен."""

    assert plan_problems(PLAN) == []


def test_plan_problems_rejects_non_positive_estimate() -> None:
    """Нулевая оценка — ошибка формата; отсутствие оценки — законно."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["estimate_hours"] = 0
    problems = plan_problems(plan)
    assert any("T-1" in problem and "estimate_hours" in problem for problem in problems)

    del plan["tasks"][0]["estimate_hours"]
    assert plan_problems(plan) == []


def test_plan_problems_cross_checks_refs_only_with_known_set() -> None:
    """Ссылки на требования проверяются только против артефактов прогона."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["requirement_refs"] = ["FR-99"]

    assert plan_problems(plan) == []
    assert any("FR-99" in problem for problem in plan_problems(plan, {"FR-1", "FR-2", "BR-1"}))


def test_plan_problems_reports_dangling_dependency() -> None:
    """Зависимость на задачу вне плана — проблема, а не молчаливая связь."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][1]["depends_on"] = ["T-9"]

    assert any("T-9" in problem for problem in plan_problems(plan))


def test_plan_problems_accepts_cross_run_prerequisites() -> None:
    """Кросс-прогонная предпосылка — законная ссылка, а не «вне плана».

    Инкрементальный прогон опирается на уже принятый план, поэтому
    `depends_on` остаётся внутриплановым, а внешняя связь объявляется
    полным id в `prerequisites`.
    """

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][1]["prerequisites"] = ["itsf:auto-001:T-4", "itsf:auto-001:T-3"]

    assert plan_problems(plan) == []


def test_plan_problems_rejects_unqualified_prerequisite() -> None:
    """Голый id в `prerequisites` — ошибка: резолвить его нечем."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][1]["prerequisites"] = ["T-1"]

    problems = plan_problems(plan)

    assert any("T-2" in problem and "prerequisites" in problem for problem in problems)


def test_plan_problems_rejects_duplicate_prerequisite() -> None:
    """Дубликат предпосылки — шум в графе, а не две связи."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][1]["prerequisites"] = ["itsf:auto-001:T-4", "itsf:auto-001:T-4"]

    problems = plan_problems(plan)

    assert any("дубликат" in problem for problem in problems)


def test_plan_problems_reports_empty_plan() -> None:
    """Пустой план — не «нет работы», а незаполненный артефакт."""

    problems = plan_problems({"tasks": [], "planning": {}})

    assert any("tasks" in problem for problem in problems)
    assert any("planning" in problem for problem in problems)


def test_export_writes_supersedes_meta(tmp_path: Path) -> None:
    """Замена прогона объявляется в файлах: так её видит `import-all`."""
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"

    report = export_taskhub(run, dest=dest, run_id="auto-009-b", supersedes=["auto-009"])

    assert report.supersedes == ["auto-009"]
    for name in ("FR-1.md", "T-1.md", "WBS-1.md"):
        assert _frontmatter(dest / name)["meta"]["supersedes"] == ["auto-009"]


def test_export_writes_prerequisite_meta(tmp_path: Path) -> None:
    """Кросс-прогонные предпосылки доезжают до frontmatter в полном виде.

    Префикс текущего прогона к ним не приклеивается: иначе импортёр искал бы
    узел в своём же прогоне и никогда его не находил.
    """

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][1]["prerequisites"] = ["itsf:auto-001:T-4"]
    run = _run_copy(tmp_path, plan)
    dest = tmp_path / "dest"

    export_taskhub(run, dest=dest, run_id="auto-009-b")

    assert _frontmatter(dest / "T-2.md")["meta"]["prerequisites"] == ["itsf:auto-001:T-4"]


def test_export_warns_when_dest_holds_another_run(tmp_path: Path) -> None:
    """Переиспользованный каталог — так бэклог и удваивается."""
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"
    export_taskhub(run, dest=dest, run_id="auto-009")

    report = export_taskhub(run, dest=dest, run_id="auto-009-b")

    assert any("auto-009" in warning and "supersedes" in warning for warning in report.warnings)


def test_export_stops_warning_once_the_takeover_is_declared(tmp_path: Path) -> None:
    """Предупреждение снимается, как только замена объявлена."""
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"
    export_taskhub(run, dest=dest, run_id="auto-009")

    report = export_taskhub(run, dest=dest, run_id="auto-009-b", supersedes=["auto-009"])

    assert report.warnings == []


def test_export_ignores_supersedes_of_itself(tmp_path: Path) -> None:
    """Прогон не вытесняет сам себя: просьба попадает в отчёт, а не в файлы."""
    run = _run_copy(tmp_path, PLAN)

    report = export_taskhub(run, dest=tmp_path / "dest", supersedes=["auto-009"])

    assert report.supersedes == []
    assert any("себя не вытесняет" in warning for warning in report.warnings)


def test_requirement_meta_names_its_artifact(tmp_path: Path) -> None:
    """`meta.document_refs` — slug артефакта, а не копия его содержимого.

    Слаг (имя файла без `.md`) выбран, чтобы будущая связь `Document ↔ WorkItem`
    сматчилась с `Document.slug` без преобразований: содержимое живёт в файле
    прогона, TaskHub хранит только ссылку.
    """
    report = export_taskhub(RUN, dest=tmp_path, run_id="test-run")

    assert report.requirements >= 15
    assert _frontmatter(tmp_path / "FR-1.md")["meta"]["document_refs"] == [
        "functional-requirements"
    ]
    assert _frontmatter(tmp_path / "UC-1.md")["meta"]["document_refs"] == ["use-cases"]


def test_every_requirement_family_names_its_own_artifact(tmp_path: Path) -> None:
    """Семейство → свой артефакт: NFR не должен указывать на FR."""
    export_taskhub(RUN, dest=tmp_path, run_id="test-run")

    expected = {
        "BR-1.md": "business-requirements",
        "FR-1.md": "functional-requirements",
        "NFR-1.md": "nonfunctional-requirements",
        "UC-1.md": "use-cases",
    }
    for name, slug in expected.items():
        refs = _frontmatter(tmp_path / name)["meta"]["document_refs"]
        assert refs == [slug], name


def test_plan_nodes_point_at_the_plan(tmp_path: Path) -> None:
    """Задача и WBS-контейнер ссылаются на план — их источник, а не артефакт роли."""
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"

    export_taskhub(run, dest=dest)

    assert _frontmatter(dest / "T-1.md")["meta"]["document_refs"] == ["plan"]
    assert _frontmatter(dest / "WBS-1.md")["meta"]["document_refs"] == ["plan"]


def test_nfr_parent_follows_an_explicit_source(tmp_path: Path) -> None:
    """NFR подчиняется BR только при явной ссылке в колонке «Источник».

    Угадывать родителя нельзя: «факт без источника — не факт». В артефактах
    v0.3 колонки «Источник» у NFR нет вовсе, поэтому связь появляется только
    тогда, когда роль её действительно указала.
    """
    run = _run_copy(tmp_path)
    (run / "nonfunctional-requirements.md").write_text(
        "# Нефункциональные требования\n\n"
        "| ID | Категория | Требование | Источник | Мера / Порог | Метод проверки |\n"
        "|---|---|---|---|---|---|\n"
        "| NFR-1 | security | Логи без персональных данных | BR-1 | 0 ПДн в логах | выборочная проверка |\n"
        "| NFR-2 | performance | Отклик списка | — | p95 <= 2 с | замер |\n",
        encoding="utf-8",
    )
    dest = tmp_path / "dest"

    export_taskhub(run, dest=dest)

    assert _frontmatter(dest / "NFR-1.md")["parent"] == "itsf:auto-009:BR-1"
    assert "parent" not in _frontmatter(dest / "NFR-2.md")


QUESTIONS = """# Открытые вопросы

| ID | Вопрос | Почему блокирует | Кто отвечает | Статус | Источник ответа | Что обновлено |
|---|---|---|---|---|---|---|
| Q-1 | Кто целевой пользователь? | От него зависят персоны | Заказчик | открыт |  |  |
| Q-2 | Контур B2C? | Меняет интеграции и платежи | Заказчик | закрыт | ответ заказчика | T-1, BR-1 |
| Q-3 | Срок хранения данных? | Юридический риск | Юрист | допущение: 1 год |  |  |
"""

RISKS = """# Risk Register

| ID | Риск | Likelihood | Impact | Risk | Владелец | Мера контроля |
|---|---|---|---|---|---|---|
| R-1 | Утечка персональных данных | high | high | high | Юрист | аудит до запуска |
| R-2 | Сроки не выдержаны | med | med | med | PM | буфер 20% |
"""

VALIDATION = """# Validation Report

## Итог

- Всего утверждений: 5
- Подтверждено: **2**
- Допущения: **2**
- Нет данных: **1**

## Следующий шаг для человека

1. Проверить обработку персональных данных.
"""


def _notes(dest: Path) -> dict[str, list[dict[str, Any]]]:
    notes: dict[str, list[dict[str, Any]]] = {}
    for kind, name in itsf_taskhub.NOTE_FILES.items():
        path = dest / "notes" / name
        if not path.is_file():
            continue
        notes[kind] = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line
        ]
    return notes


def test_questions_and_risks_become_notes(tmp_path: Path) -> None:
    """Вопрос → заметка по статусу, риск → находка; связи ведут на узлы прогона."""
    run = _run_copy(tmp_path, PLAN)
    (run / "open-questions.md").write_text(QUESTIONS, encoding="utf-8")
    (run / "risk-register.md").write_text(RISKS, encoding="utf-8")
    dest = tmp_path / "dest"

    report = export_taskhub(run, dest=dest)

    assert report.notes == {"decision": 1, "insight": 3, "blocker": 1}
    notes = _notes(dest)

    blocked = notes["blocker"][0]
    assert blocked["id"] == "itsf:auto-009:Q-1"
    assert blocked["status"] == "открыт"
    assert "персоны" in blocked["reason"]

    closed = next(note for note in notes["decision"] if note["id"] == "itsf:auto-009:Q-2")
    assert closed["tickets"] == ["itsf:auto-009:T-1", "itsf:auto-009:BR-1"]
    assert "ответ заказчика" in closed["decision"]

    assumption = next(note for note in notes["insight"] if note["id"] == "itsf:auto-009:Q-3")
    assert "Допущение" in assumption["note"]

    risk = next(note for note in notes["insight"] if note["id"] == "itsf:auto-009:R-1")
    assert risk["status"] == "high"
    assert "владелец: Юрист" in risk["reason"]


def test_validation_verdict_becomes_a_decision(tmp_path: Path) -> None:
    """Вердикт валидации — заметка с числами из артефакта, а не с оценкой модели."""
    run = _run_copy(tmp_path)
    (run / "validation-report.md").write_text(VALIDATION, encoding="utf-8")
    dest = tmp_path / "dest"

    export_taskhub(run, dest=dest)

    verdict = next(
        note for note in _notes(dest)["decision"] if note["id"] == "itsf:auto-009:validation"
    )
    assert verdict["status"] == "needs_review"
    assert "подтверждено 2" in verdict["title"]
    assert "без данных 1" in verdict["title"]
    assert "Проверить обработку" in verdict["note"]


def test_closed_question_keeps_the_answer_from_the_status(tmp_path: Path) -> None:
    """В chat-прогонах ответ записан прямо в статусе — он не должен потеряться."""
    run = _run_copy(tmp_path)
    (run / "open-questions.md").write_text(
        "# Открытые вопросы\n\n"
        "| ID | Вопрос | Почему блокирует | Кто отвечает | Статус |\n"
        "|---|---|---|---|---|\n"
        "| Q-1 | Какой контур? | Меняет платежи | Заказчик | закрыт: B2C, только клиенты |\n",
        encoding="utf-8",
    )
    dest = tmp_path / "dest"

    export_taskhub(run, dest=dest)

    note = _notes(dest)["decision"][0]
    assert note["id"] == "itsf:auto-009:Q-1"
    assert "B2C" in note["decision"]


def test_validation_without_summary_is_reported(tmp_path: Path) -> None:
    """Артефакт без «Итога» — дефект, а не «вердикта нет»."""
    run = _run_copy(tmp_path)
    (run / "validation-report.md").write_text("# Validation Report\n\nБез итога.\n", encoding="utf-8")

    report = export_taskhub(run, dest=tmp_path / "dest")

    assert any("Итог" in warning for warning in report.warnings)


def test_dry_run_counts_notes_without_writing_them(tmp_path: Path) -> None:
    """`--dry-run` показывает, что будет записано, и ничего не создаёт."""
    run = _run_copy(tmp_path)
    (run / "open-questions.md").write_text(QUESTIONS, encoding="utf-8")

    report = export_taskhub(run, dest=tmp_path / "dest", dry_run=True)

    assert report.notes["blocker"] == 1
    assert not (tmp_path / "dest" / "notes").exists()


def test_notes_are_deterministic(tmp_path: Path) -> None:
    """Заметки попадают в git: повторный экспорт не должен давать дифф."""
    run = _run_copy(tmp_path, PLAN)
    (run / "open-questions.md").write_text(QUESTIONS, encoding="utf-8")
    (run / "risk-register.md").write_text(RISKS, encoding="utf-8")
    (run / "validation-report.md").write_text(VALIDATION, encoding="utf-8")

    export_taskhub(run, dest=tmp_path / "first")
    export_taskhub(run, dest=tmp_path / "second")

    for name in itsf_taskhub.NOTE_FILES.values():
        first = (tmp_path / "first" / "notes" / name).read_bytes()
        second = (tmp_path / "second" / "notes" / name).read_bytes()
        assert first == second


def test_json_format_writes_a_single_transport_file(tmp_path: Path) -> None:
    """`--format json` — один файл: узлы и заметки в одной структуре."""
    run = _run_copy(tmp_path, PLAN)
    (run / "risk-register.md").write_text(RISKS, encoding="utf-8")
    dest = tmp_path / "dest"

    report = export_taskhub(run, dest=dest, output_format="json")

    assert report.files == ["taskhub.json"]
    assert report.notes == {"insight": 2}
    payload = json.loads((dest / "taskhub.json").read_text(encoding="utf-8"))
    assert payload["run_id"] == "auto-009"
    assert payload["supersedes"] == []
    node = next(item for item in payload["nodes"] if item["id"] == "itsf:auto-009:T-1")
    assert node["type"] == "task"
    assert node["meta"]["document_refs"] == ["plan"]
    assert any(note["id"] == "itsf:auto-009:R-1" for note in payload["notes"])
    assert not (dest / "T-1.md").exists()
    assert not (dest / "notes").exists()


def test_ai_tasks_format_exports_only_work(tmp_path: Path) -> None:
    """`ai/tasks` не умеет требования: экспортируются только задачи, об этом сказано."""
    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"

    report = export_taskhub(run, dest=dest, output_format="ai-tasks")

    assert report.files == ["T-1.md", "T-2.md"]
    assert any("не представимы" in warning for warning in report.warnings)
    first = (dest / "T-1.md").read_text(encoding="utf-8")
    assert first.startswith("# T-1: API заметок")
    assert "- **Priority**: P0" in first
    assert "## RICE" in first
    assert "- Effort: 16 h" in first
    assert "- [ ] unit tests" in first
    second = (dest / "T-2.md").read_text(encoding="utf-8")
    assert "- **Depends on**: T-1" in second
    assert not (dest / "FR-1.md").exists()


def test_unknown_format_is_rejected(tmp_path: Path) -> None:
    """Опечатка в формате — ошибка, а не тихий md."""
    with pytest.raises(ExportError):
        export_taskhub(RUN, dest=tmp_path / "dest", output_format="yaml")


def _set_tracker_state(path: Path, status: str, rice: dict[str, Any] | None = None) -> None:
    """Сымитировать трекер: он двигает статус и может добавить приоритизацию."""

    text = path.read_text(encoding="utf-8")
    _, block, body = text.split("---", 2)
    front = yaml.safe_load(block)
    front["status"] = status
    if rice is not None:
        front.setdefault("meta", {})["rice"] = rice
    rendered = yaml.safe_dump(front, allow_unicode=True, sort_keys=False)
    path.write_text(f"---\n{rendered}---\n{body}", encoding="utf-8")


def test_reexport_keeps_tracker_status_and_rice(tmp_path: Path) -> None:
    """Экспорт перегенерирует артефакт, но не отменяет архив трекера (M29).

    Без этого рутинный `taskhub-export` возвращал бы `backlog` закрытым задачам
    и сбрасывал бы приоритизацию, которую человек выставил в TaskHub.
    """

    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"
    export_taskhub(run, dest=dest, run_id="auto-009")
    _set_tracker_state(dest / "T-1.md", "archived", {"R": 2, "I": 3, "C": 0.8})

    report = export_taskhub(run, dest=dest, run_id="auto-009")

    front = _frontmatter(dest / "T-1.md")
    assert front["status"] == "archived"
    assert front["meta"]["rice"] == {"R": 2, "I": 3, "C": 0.8}
    assert report.statuses_preserved == 1
    # План не менялся: содержимое остаётся перегенерированным.
    assert front["meta"]["story_points"] == 5


def test_reset_status_restores_the_plan(tmp_path: Path) -> None:
    """`--reset-status` — осознанная полная регенерация, а не поведение по умолчанию."""

    run = _run_copy(tmp_path, PLAN)
    dest = tmp_path / "dest"
    export_taskhub(run, dest=dest, run_id="auto-009")
    _set_tracker_state(dest / "T-1.md", "archived", {"R": 2, "I": 3, "C": 0.8})

    report = export_taskhub(run, dest=dest, run_id="auto-009", reset_status=True)

    front = _frontmatter(dest / "T-1.md")
    assert front["status"] == "backlog"
    assert "rice" not in front["meta"]
    assert report.statuses_preserved == 0


def test_rice_from_plan_reaches_meta(tmp_path: Path) -> None:
    """RICE из плана доезжает до `meta.rice`: без него гейт `ready` непроходим."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["rice"] = {"R": 2, "I": 3, "C": 0.8, "score": 1.2}
    run = _run_copy(tmp_path, plan)
    dest = tmp_path / "dest"

    export_taskhub(run, dest=dest, run_id="auto-009")

    assert _frontmatter(dest / "T-1.md")["meta"]["rice"] == {
        "R": 2,
        "I": 3,
        "C": 0.8,
        "score": 1.2,
    }


def test_plan_problems_rejects_incomplete_rice() -> None:
    """Половина RICE — ошибка плана: иначе гейт `ready` упадёт уже на импорте."""

    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["rice"] = {"R": 2, "I": 0, "C": 0.8}

    problems = plan_problems(plan)

    assert any("rice.I" in problem for problem in problems)


def test_reexport_keeps_hand_written_notes(tmp_path: Path) -> None:
    """ADR, дописанные человеком, не исчезают при повторном экспорте.

    Экспортёр выводит заметки только из артефактов прогона; всё остальное в
    `notes/*.jsonl` написано руками и должно пережить рутинный экспорт.
    """

    run = _run_copy(tmp_path, PLAN)
    # Заметки выводятся из артефактов прогона: риски дают `findings.jsonl`.
    shutil.copy2(RUN / "risk-register.md", run / "risk-register.md")
    dest = tmp_path / "dest"
    export_taskhub(run, dest=dest, run_id="auto-009")
    notes_file = dest / "notes" / "findings.jsonl"
    before = [json.loads(line) for line in notes_file.read_text(encoding="utf-8").splitlines()]
    extra = {"id": "itsf:auto-009:ADR-99", "title": "ADR-99: ручное решение", "decision": "kept"}
    with notes_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(extra, ensure_ascii=False) + "\n")

    export_taskhub(run, dest=dest, run_id="auto-009")

    after = [json.loads(line) for line in notes_file.read_text(encoding="utf-8").splitlines()]
    ids = [record["id"] for record in after]
    assert "itsf:auto-009:ADR-99" in ids
    assert all(record["id"] in ids for record in before)
