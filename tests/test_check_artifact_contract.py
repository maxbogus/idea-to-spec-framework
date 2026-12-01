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

from check_artifact_contract import (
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
