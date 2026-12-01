"""Контракты сверки контракта артефактов (`scripts/check_artifact_contract.py`).

Зачем. Сборщик артефактов раскладывает ответы ролей по файлам прогона. Если
контракт разойдётся с шаблонами или с примерами ответа роли, расхождение
заметит только человек, читающий прогон: формат таблицы станет не тем, что
проверяет `check_run`, и прогон провалит на формате вместо содержания.

Тесты фиксируют три свойства:
- детектор находит настоящее расхождение (колонка не покрыта контрактом);
- он не срабатывает на согласованном контракте (нет ложных находок);
- он ловит поле, которого нет в ответе роли (сборщик не прочитает то, чего
  в ответе не бывает).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from check_artifact_contract import (
    _covered_fields,
    check_all,
    check_artifact,
    load_contract,
    main,
    template_tables,
)
from idea_to_spec.paths import REPO_ROOT

#: Корень репозитория.
ROOT = REPO_ROOT


def _schema_fields() -> dict[str, set[str]]:
    """Поля верхнего уровня ответа каждой роли — как это делает проверка."""

    from check_artifact_contract import _schema_fields as schema_fields

    return schema_fields(ROOT)


def test_contract_covers_every_template_column() -> None:
    """Колонки каждого шаблона покрыты контрактом — иначе сборщик их не заполнит."""
    assert check_all(ROOT) == [], "контракт артефактов разошёлся с шаблонами и ответами ролей"


def test_contract_file_exists() -> None:
    """Файл контракта на месте и читается."""
    contract = load_contract(ROOT / "prompts" / "artifact-contract.yaml")
    assert contract["version"] == 1
    assert contract["artifacts"], "список артефактов пуст"


def test_template_tables_are_parsed() -> None:
    """Шаблон разбирается на якорь раздела и колонки таблицы."""
    tables = template_tables(ROOT / "templates" / "personas.md")
    assert tables, "в шаблоне персон нет таблиц"
    anchor, columns = tables[0]
    assert anchor == "Персоны"
    assert "Синтетика?" in columns


def test_missing_column_is_reported() -> None:
    """Колонка шаблона, не покрытая контрактом, — проблема."""
    artifact = {
        "file": "personas.md",
        "template": "personas.md",
        "role": "business-analyst",
        "anchor": "Персоны",
        "source": "personas",
        "columns": {"Персона": "name"},
    }
    problems = check_artifact(artifact, ROOT, _schema_fields())
    assert problems, "непокрытая колонка шаблона не замечена"
    assert any("колонки шаблона не покрыты контрактом" in problem for problem in problems)


def test_extra_column_is_reported() -> None:
    """Колонка контракта, которой нет в шаблоне, — проблема."""
    artifact = {
        "file": "personas.md",
        "template": "personas.md",
        "role": "business-analyst",
        "anchor": "Персоны",
        "source": "personas",
        "columns": {
            "Персона": "name",
            "Роль": "role",
            "Контекст": "context",
            "Задача": "job",
            "Что мешает": "obstacle",
            "Синтетика?": "synthetic",
            "Лишняя": "extra",
        },
    }
    problems = check_artifact(artifact, ROOT, _schema_fields())
    assert any("которых нет в шаблоне" in problem for problem in problems)


def test_unknown_anchor_is_reported() -> None:
    """Якорь, которого нет в шаблоне, — проблема."""
    artifact = {
        "file": "personas.md",
        "template": "personas.md",
        "role": "business-analyst",
        "anchor": "Несуществующий раздел",
        "source": "personas",
        "columns": {"Персона": "name"},
    }
    problems = check_artifact(artifact, ROOT, _schema_fields())
    assert any("нет раздела" in problem for problem in problems)


def test_field_absent_in_role_answer_is_reported() -> None:
    """Поле, которого нет в ответе роли, — проблема: сборщик его не прочитает."""
    artifact = {
        "file": "personas.md",
        "template": "personas.md",
        "role": "business-analyst",
        "anchor": "Персоны",
        "source": "personas",
        "columns": {
            "Персона": "name",
            "Роль": "role",
            "Контекст": "context",
            "Задача": "job",
            "Что мешает": "obstacle",
            "Синтетика?": "нет_такого_поля",
        },
    }
    problems = check_artifact(artifact, ROOT, _schema_fields())
    assert any("не разрешается в объекте" in problem for problem in problems)


def test_unknown_source_field_is_reported() -> None:
    """Поле ответа, не объявленное в схеме роли, — проблема."""
    artifact = {
        "file": "personas.md",
        "template": "personas.md",
        "role": "business-analyst",
        "anchor": "Персоны",
        "source": "нет_такого_поля",
        "columns": {"Персона": "name"},
    }
    problems = check_artifact(artifact, ROOT, _schema_fields())
    assert any("не объявлено в схеме роли" in problem for problem in problems)


def test_main_returns_zero_on_consistent_contract() -> None:
    """Согласованный контракт — код возврата 0."""
    assert main([]) == 0


def test_duplicate_artifact_is_reported(tmp_path: Path) -> None:
    """Артефакт, описанный дважды, — проблема (две правды об одном файле)."""
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "artifact-contract.yaml").write_text(
        "version: 1\n"
        "artifacts:\n"
        "  - file: personas.md\n"
        "    template: personas.md\n"
        "    role: business-analyst\n"
        "    anchor: Персоны\n"
        "    source: personas\n"
        "    columns:\n"
        "      Персона: name\n"
        "  - file: personas.md\n"
        "    template: personas.md\n"
        "    role: business-analyst\n"
        "    anchor: Персоны\n"
        "    source: personas\n"
        "    columns:\n"
        "      Персона: name\n",
        encoding="utf-8",
    )
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("описан дважды" in problem for problem in problems)


def _dropped_contract(dropped: list[dict[str, str]]) -> dict[str, Any]:
    """Контракт с объявлением отброшенных полей.

    Args:
        dropped: Список записей «роль → поле → причина».

    Returns:
        Разобранный словарь контракта.
    """

    return {
        "version": 1,
        "dropped_fields": dropped,
        "artifacts": [
            {
                "file": "personas.md",
                "template": "personas.md",
                "role": "business-analyst",
                "anchor": "Персоны",
                "source": "personas",
                "columns": {"Персона": "name", "Роль": "role"},
            },
            {
                "file": "open-questions.md",
                "template": "open-questions.md",
                "recipe": "questions",
                "anchor": "Открытые вопросы",
                "columns": {"ID": {"recipe": "question_id"}},
            },
        ],
    }


def _write_contract(tmp_path: Path, contract: dict[str, Any]) -> None:
    """Записать контракт и схемы ответов во временный каталог.

    Схемы нужны проверке покрытия: без них она не знает, какие поля есть в
    ответе роли, и нечего сверять.

    Args:
        tmp_path: Временный каталог pytest.
        contract: Контракт для записи.
    """

    prompts = tmp_path / "prompts"
    prompts.mkdir(exist_ok=True)
    (prompts / "artifact-contract.yaml").write_text(
        yaml.safe_dump(contract, allow_unicode=True), encoding="utf-8"
    )
    (prompts / "schemas.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "roles": {
                    "business-analyst": {
                        "prompt": "prompts/roles/business-analyst.md",
                        "fields": {
                            "personas": {"type": "array", "items": "object"},
                            "open_questions": {"type": "array", "items": "string"},
                            "contour": {"type": "string"},
                        },
                    }
                },
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    # Шаблон нужен проверке колонок: без него артефакт выглядит «без шаблона».
    templates = tmp_path / "templates"
    templates.mkdir(exist_ok=True)
    (templates / "personas.md").write_text(
        "# Персоны\n\n| Персона | Роль |\n|---|---|\n", encoding="utf-8"
    )
    (templates / "open-questions.md").write_text(
        "# Открытые вопросы\n\n| ID |\n|---|\n", encoding="utf-8"
    )


def test_uncovered_role_field_is_reported(tmp_path: Path) -> None:
    """Поле ответа роли, не покрытое контрактом, — проблема.

    Проверка была односторонней: «объявленное поле существует» проверялось,
    а «существующее поле объявлено» — нет. Из-за этого 49 полей ответов
    ролей не попадали ни в один артефакт, и расхождение замечал только
    человек (F054).
    """
    _write_contract(tmp_path, _dropped_contract([]))
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("не покрыто контрактом" in problem for problem in problems), problems


def test_dropped_field_with_reason_is_accepted(tmp_path: Path) -> None:
    """Явно отброшенное поле с причиной — не проблема.

    Часть полей ответа роли не должна попадать в артефакт: `orchestrator.mode`
    существует не для таблицы, а для маршрутизации прогона. Запрещать такое
    молча нельзя — значит, объявление обязано быть явным и с причиной.
    """
    _write_contract(
        tmp_path,
        _dropped_contract(
            [
                {
                    "role": "business-analyst",
                    "field": "contour",
                    "reason": "несёт контур, но контракт его пока не проводит",
                }
            ]
        ),
    )
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert not [p for p in problems if "не покрыто контрактом" in p], problems


def test_dropped_field_without_reason_is_reported(tmp_path: Path) -> None:
    """Объявление без причины — проблема: объяснение обязательно.

    Иначе `dropped_fields` превращается в тихий allowlist, который ничего не
    объясняет, — то же самое, что мы чиним, только в другой форме.
    """
    _write_contract(
        tmp_path,
        _dropped_contract([{"role": "business-analyst", "field": "personas"}]),
    )
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("без причины" in problem for problem in problems), problems


def test_dropped_unknown_field_is_reported(tmp_path: Path) -> None:
    """Объявление поля, которого нет в ответе роли, — проблема.

    Allowlist, который ссылается на несуществующие поля, ничего не
    разрешает: реальное расхождение он всё равно пропустит.
    """
    _write_contract(
        tmp_path,
        _dropped_contract(
            [
                {
                    "role": "business-analyst",
                    "field": "нет_такого_поля",
                    "reason": "несуществующее поле",
                }
            ]
        ),
    )
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("нет_такого_поля" in problem for problem in problems), problems


def test_stale_dropped_declaration_is_reported(tmp_path: Path) -> None:
    """Объявление закрытого долга — проблема: оно описывает несуществующий долг.

    Объявление с `task` — это долг: поле должно попасть в артефакт. Когда долг
    закрыт, объявление надо удалить. Оставить его молча — значит сохранить
    запись о несуществующей проблеме, то есть ту же тихую правду, ради
    устранения которой объявление и введено.

    Поле `personas` покрыто колонкой артефакта — значит долг на него закрыт,
    и объявление устарело.
    """
    _write_contract(
        tmp_path,
        _dropped_contract(
            [
                {
                    "role": "business-analyst",
                    "field": "personas",
                    "reason": "должно было попасть в отдельный артефакт",
                    "task": "D1",
                }
            ]
        ),
    )
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("устарело" in problem for problem in problems), problems


def test_copy_artifact_covers_every_field_of_its_role() -> None:
    """Ответ роли, копируемый целиком, ведёт в артефакт ВСЕМИ полями.

    `plan.json` объявлен с `copy: true` — ответ Project Manager копируется
    в файл как есть. Значит `tasks`, `roadmap`, `review_points` и `planning`
    уже попадают в прогон, и объявлять их долгом нельзя: объявление
    описывало бы несуществующую проблему.
    """
    contract = yaml.safe_load(
        (ROOT / "prompts" / "artifact-contract.yaml").read_text(encoding="utf-8")
    )
    covered = _covered_fields(contract, _schema_fields())
    copy_roles = {
        str(artifact.get("role"))
        for artifact in contract.get("artifacts") or []
        if artifact.get("copy")
    }
    assert copy_roles, "в контракте нет ни одного артефакта с copy: true"

    schemas = yaml.safe_load(
        (ROOT / "prompts" / "schemas.yaml").read_text(encoding="utf-8")
    )
    for role in copy_roles:
        fields = set(schemas["roles"][role].get("fields", {}))
        assert fields <= covered.get(role, set()), (
            f"роль «{role}» копируется целиком, но её поля "
            f"{sorted(fields - covered.get(role, set()))} не считаются покрытыми"
        )


def test_missing_producer_is_reported(tmp_path: Path) -> None:
    """Артефакт без объявленного producer — проблема.

    Граница «кто пишет артефакт» нигде не была объявлена: сборщик, агент
    или субагент — машина не различала, и артефакт мог молча остаться
    шаблоном (F053, D030).
    """
    _write_contract(tmp_path, _dropped_contract([]))
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("producer" in problem for problem in problems), problems


def test_unknown_producer_is_reported(tmp_path: Path) -> None:
    """Неизвестное значение producer — проблема с понятным текстом."""
    contract = _dropped_contract([])
    contract["artifacts"][0]["producer"] = "робот"
    _write_contract(tmp_path, contract)
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("producer" in problem and "робот" in problem for problem in problems), problems


def test_known_producer_values_are_accepted(tmp_path: Path) -> None:
    """Все три известных значения producer принимаются."""
    for producer in ("collector", "agent", "subagent"):
        contract = _dropped_contract([])
        contract["artifacts"][0]["producer"] = producer
        contract["artifacts"][1]["producer"] = producer
        _write_contract(tmp_path, contract)
        from check_artifact_contract import check_all as check_all_at

        problems = check_all_at(tmp_path)
        assert not [p for p in problems if "producer" in p], (producer, problems)


def test_template_collector_artifact_is_reported(tmp_path: Path) -> None:
    """Артефакт сборщика, оставшийся шаблонным, — проблема прогона.

    Сборщик обещан заполнить файл из ответа роли, но не заполнил: файл
    побайтово совпадает с шаблоном. Прогон при этом выглядит собранным —
    ровно тот случай, который объявление `producer` делает видимым (D030).
    """
    from check_run import template_artifacts_left_unfilled

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    template = tmp_path / "templates"
    template.mkdir()
    (template / "personas.md").write_text(
        "# Персоны\n\n| Персона | Роль |\n|---|---|\n", encoding="utf-8"
    )
    (run_dir / "personas.md").write_text(
        (template / "personas.md").read_text(encoding="utf-8"), encoding="utf-8"
    )

    problems = template_artifacts_left_unfilled(run_dir, template)
    assert any("personas.md" in problem for problem in problems), problems


def test_filled_collector_artifact_is_not_reported(tmp_path: Path) -> None:
    """Заполненный артефакт сборщика — не проблема."""
    from check_run import template_artifacts_left_unfilled

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    template = tmp_path / "templates"
    template.mkdir()
    (template / "personas.md").write_text(
        "# Персоны\n\n| Персона | Роль |\n|---|---|\n", encoding="utf-8"
    )
    (run_dir / "personas.md").write_text(
        "# Персоны\n\n| Персона | Роль |\n|---|---|\n| P-1 «Имя» | пользователь |\n",
        encoding="utf-8",
    )

    assert template_artifacts_left_unfilled(run_dir, template) == []


def test_agent_artifact_left_as_template_is_not_reported(tmp_path: Path) -> None:
    """Артефакт агента и субагента шаблонным остаётся — это не дефект.

    Их наполняет человек или субагент, а не сборщик: проверять заполненность
    шаблоном здесь нельзя, иначе проверка ругалась бы на нормальный прогон.
    """
    from check_run import template_artifacts_left_unfilled

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    template = tmp_path / "templates"
    template.mkdir()
    (template / "validation-report.md").write_text("# Validation Report\n", encoding="utf-8")
    (run_dir / "validation-report.md").write_text(
        "# Validation Report\n", encoding="utf-8"
    )

    assert template_artifacts_left_unfilled(run_dir, template) == []


def test_live_contract_declares_producer_for_every_artifact() -> None:
    """Живой контракт объявляет producer у каждого артефакта."""
    contract = yaml.safe_load(
        (ROOT / "prompts" / "artifact-contract.yaml").read_text(encoding="utf-8")
    )
    artifacts = contract.get("artifacts") or []
    assert artifacts, "контракт пуст"
    for artifact in artifacts:
        assert artifact.get("producer"), (
            f"артефакт «{artifact.get('file')}» не объявляет producer"
        )


def test_contract_declares_every_dropped_field() -> None:
    """Живой контракт объявляет каждое поле, не попадающее в артефакты.

    F049: 52 поля из 66 ответов ролей не вели ни в один артефакт. Без явного
    объявления это выглядит как «так задумано», а на деле означает, что ответ
    роли молча исчезает.
    """
    contract = yaml.safe_load(
        (ROOT / "prompts" / "artifact-contract.yaml").read_text(encoding="utf-8")
    )
    dropped = {
        (str(entry.get("role")), str(entry.get("field")))
        for entry in contract.get("dropped_fields") or []
    }
    assert dropped, "контракт не объявляет ни одного отброшенного поля"

    schemas = yaml.safe_load(
        (ROOT / "prompts" / "schemas.yaml").read_text(encoding="utf-8")
    )
    covered = _covered_fields(contract, _schema_fields())
    for role, spec in schemas["roles"].items():
        for field in spec.get("fields", {}):
            if field in covered.get(role, set()):
                continue
            assert (role, field) in dropped, (
                f"поле «{role}.{field}» не покрыто контрактом и не объявлено "
                "в dropped_fields"
            )
