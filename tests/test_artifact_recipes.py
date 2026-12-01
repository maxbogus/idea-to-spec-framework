"""Реестр рецептов сборщика артефактов (`scripts/idea_to_spec/recipes.py`).

Зачем. В `prompts/artifact-contract.yaml` артефакт может объявить `recipe:` —
способ собрать файл не из ответа одной роли, а из нескольких источников.
Пока рецепты были разбросаны по писателю (`matrix`, `spec` — два частных
обработчика, остальные молча пропускались), объявление рецепта в контракте
ничего не проверялось: имя рецепта не сверялось ни с чем, а «рецепт есть, но
писатель его не умеет» выглядело как успех.

Измерено: `open-questions.md` объявлен с `recipe: questions` и десятью
колонками — а писатель этот рецепт не реализует, и файл остаётся шаблонным
(F045). Контракт при этом считался согласованным.

Тесты фиксируют:
- реестр — единственный источник правды: имя рецепта → поля, которые он
  читает, и признак «реализован»;
- контракт, объявляющий неизвестный рецепт, — проблема;
- контракт, объявляющий нереализованный рецепт, — проблема с понятным текстом;
- согласованный контракт проходит проверку без ложных находок.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from check_artifact_contract import check_all
from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.recipes import RECIPE_FIELDS, is_implemented, is_known_recipe

#: Корень репозитория.
ROOT = REPO_ROOT


def _contract_with_recipe(recipe: str) -> dict[str, Any]:
    """Контракт с одним артефактом, объявляющим указанный рецепт.

    Args:
        recipe: Имя рецепта.

    Returns:
        Разобранный словарь контракта.
    """

    return {
        "version": 1,
        "artifacts": [
            {
                "file": "open-questions.md",
                "template": "open-questions.md",
                "recipe": recipe,
                "anchor": "Открытые вопросы",
                "columns": {"ID": {"recipe": "question_id"}},
            }
        ],
    }


def _write_contract(tmp_path: Path, contract: dict[str, Any]) -> Path:
    """Записать контракт во временный каталог.

    Args:
        tmp_path: Временный каталог pytest.
        contract: Контракт для записи.

    Returns:
        Путь к записанному файлу контракта.
    """

    prompts = tmp_path / "prompts"
    prompts.mkdir(exist_ok=True)
    path = prompts / "artifact-contract.yaml"
    path.write_text(
        yaml.safe_dump(contract, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


def test_recipe_registry_lists_every_declared_recipe() -> None:
    """Каждый рецепт контракта объявлен в реестре — иначе проверка молчит."""
    contract = yaml.safe_load(
        (ROOT / "prompts" / "artifact-contract.yaml").read_text(encoding="utf-8")
    )
    declared = {
        str(artifact.get("recipe"))
        for artifact in contract["artifacts"]
        if artifact.get("recipe")
    }
    for recipe in declared:
        assert is_known_recipe(recipe), f"рецепт «{recipe}» не объявлен в реестре"


def test_recipe_registry_declares_required_fields() -> None:
    """Реестр знает, какие поля ответа читает каждый рецепт.

    Пустой кортеж — законный случай: рецепт не читает поля ответа роли
    напрямую (`matrix` собирается из требований и плана, `spec` — из двух
    готовых ответов, `gates` — из вердиктов гейта). Но рецепт, который
    читает ответ роли, обязан объявить, какие именно поля.
    """

    for recipe, fields in RECIPE_FIELDS.items():
        assert isinstance(fields, tuple), f"рецепт «{recipe}»: поля не кортеж"
    assert RECIPE_FIELDS["questions"], "рецепт questions читает open_questions и обязан это объявить"


def test_unknown_recipe_is_reported(tmp_path: Path) -> None:
    """Контракт с неизвестным рецептом — проблема: писатель его не умеет."""
    _write_contract(tmp_path, _contract_with_recipe("нет_такого_рецепта"))
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("неизвестный рецепт" in problem for problem in problems), problems


def test_unimplemented_recipe_is_reported(tmp_path: Path) -> None:
    """Рецепт, объявленный, но не реализованный, — проблема с понятным текстом."""
    recipe = "не_реализован"
    assert is_known_recipe(recipe) is False or not is_implemented(recipe)
    _write_contract(tmp_path, _contract_with_recipe(recipe))
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any("рецепт" in problem for problem in problems), problems


def test_consistent_contract_passes_without_false_positives() -> None:
    """Согласованный контракт проходит проверку без ложных находок."""
    assert check_all(ROOT) == [], "контракт артефактов разошёлся с шаблонами и реестром рецептов"


def test_questions_recipe_is_implemented() -> None:
    """`questions` — не объявленное, а реализованное обещание (F045)."""
    assert is_known_recipe("questions")
    assert is_implemented("questions"), "рецепт questions объявлен в контракте, но не реализован"


def _contract_with_section_recipe(recipe: str) -> dict[str, Any]:
    """Контракт с артефактом, у секции которого указан рецепт.

    Args:
        recipe: Имя рецепта секции.

    Returns:
        Разобранный словарь контракта.
    """

    return {
        "version": 1,
        "artifacts": [
            {
                "file": "business-requirements.md",
                "template": "business-requirements.md",
                "role": "business-analyst",
                "anchor": "Бизнес-требования",
                "source": "business_requirements",
                "sections": [{"recipe": recipe, "role": "business-analyst"}],
                "columns": {"ID": "id"},
            }
        ],
    }


def test_unknown_section_recipe_is_reported(tmp_path: Path) -> None:
    """Неизвестный рецепт СЕКЦИИ — проблема: писатель его молча пропустит.

    Тот же класс, что F045, но на уровень глубже: `artifact.get("recipe")`
    проверял только рецепт артефакта, а рецепты в `sections:` не сверялись
    ни с чем — `_apply_sections` игнорирует неизвестное имя молча.
    """
    _write_contract(tmp_path, _contract_with_section_recipe("нет_такого_рецепта"))
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any(
        "неизвестный рецепт" in problem for problem in problems
    ), problems


def test_unimplemented_section_recipe_is_reported(tmp_path: Path) -> None:
    """Рецепт секции, объявленный, но не реализованный, — проблема.

    Иначе секция остаётся шаблонной, а прогон выглядит собранным: файл
    записан, `check_run` его читает, и никто не знает, что раздел пуст.
    """
    recipe = "не_реализован"
    assert is_known_recipe(recipe) is False or not is_implemented(recipe)
    _write_contract(tmp_path, _contract_with_section_recipe(recipe))
    from check_artifact_contract import check_all as check_all_at

    problems = check_all_at(tmp_path)
    assert any(
        "рецепт" in problem and recipe in problem for problem in problems
    ), problems


def test_section_recipes_are_registered() -> None:
    """Каждый рецепт секции контракта объявлен в реестре и реализован.

    Реестр — единственный источник правды (D029): имя рецепта в контракте
    обязано быть известно реестру, иначе проверка молчит.
    """
    contract = yaml.safe_load(
        (ROOT / "prompts" / "artifact-contract.yaml").read_text(encoding="utf-8")
    )
    section_recipes = {
        str(section.get("recipe"))
        for artifact in contract["artifacts"]
        for section in (artifact.get("sections") or [])
        if section.get("recipe")
    }
    assert section_recipes, "в контракте нет ни одного рецепта секции — проверка нечего проверять"
    for recipe in section_recipes:
        assert is_known_recipe(recipe), f"рецепт секции «{recipe}» не объявлен в реестре"
        assert is_implemented(recipe), f"рецепт секции «{recipe}» не реализован писателем"

