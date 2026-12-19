"""Реестр рецептов сборщика артефактов.

Зачем отдельный файл. Рецепт — способ собрать артефакт не из ответа одной
роли, а из нескольких источников: матрица трассировки (требования + план),
спецификация (System Analyst + Architect), реестр вопросов (несколько ролей).
Имя рецепта объявляется в `prompts/artifact-contract.yaml`.

До этого файла имя рецепта ни с чем не сверялось: писатель знал два частных
обработчика (`matrix`, `spec`), а всё остальное с `recipe:` молча пропускалось.
Объявленный, но не реализованный рецепт выглядел как успех — контракт
проходил проверку, а файл оставался шаблонным. Измерено: `open-questions.md`
объявлен с `recipe: questions` и десятью колонками, и писатель его не умеет
(F045) — `open_questions` из ответов ролей никогда не попадал в реестр.

Здесь — единственный источник правды:
- `RECIPE_FIELDS` — имя рецепта → поля ответа роли, которые он читает;
- `is_known_recipe` — объявлен ли рецепт вообще;
- `is_implemented` — умеет ли его писатель.

Проверка `scripts/check_artifact_contract.py` сверяет контракт с этим
реестром: неизвестный рецепт и объявленный, но не реализованный — проблемы.
"""

from __future__ import annotations

#: Поля ответа роли, которые читает каждый рецепт.
#:
#: Пустой кортеж означает «рецепт не читает поля ответа напрямую»: он
#: собирает файл из других артефактов или из готового ответа целиком.
#:
#: Здесь три вида рецептов, и различать их важно:
#:
#: - **ячейки** — способ собрать значение одной клетки таблицы (`risk_score`,
#:   `persona_cell`, `question_*`); они живут в `check_artifact_contract.py`,
#:   потому что читают поля объекта ответа;
#: - **артефакта** — способ собрать целый файл (`matrix`, `spec`,
#:   `questions`); они объявляются ключом `recipe` у записи контракта;
#: - **секции** — способ заполнить один раздел файла (`scope`,
#:   `acceptance_criteria`, `adr`, `data_section`); они объявляются ключом
#:   `recipe` внутри `sections` записи контракта.
#:
#: Все три вида проверяются одним реестром. До этого рецепты секций не
#: сверялись ни с чем, и `_apply_sections` игнорировал неизвестное имя молча
#: (F048) — тот же класс тихого пропуска, что F045, но на уровень глубже.
RECIPE_FIELDS: dict[str, tuple[str, ...]] = {
    # Матрица трассировки — производная: требования + план.
    "matrix": (),
    # Спецификация — два ответа ролей в один файл.
    "spec": (),
    # Реестр вопросов — объединение `open_questions` нескольких ролей.
    "questions": ("open_questions",),
    # Вердикты гейтов — из раздела «Гейты» ответа гейта.
    "gates": (),
    # Сводная таблица гейтов в run-report — из тех же вердиктов.
    "gates_table": (),
    # Ответ роли копируется целиком (plan.json).
    "copy": (),
    # Kanban-доска — производная: из статусов задач `tasks[].status`.
    "kanban": ("tasks",),
    # --- рецепты секций ---
    # Приоритезация скоупа (MoSCoW) — из `scope` Business Analyst.
    "scope": ("scope",),
    # Критерии приёмки бизнес-требований — из `acceptance_criteria` BA.
    "acceptance_criteria": ("acceptance_criteria",),
    # ADR — из `adr` Architect.
    "adr": ("adr",),
    # Раздел «Данные и безопасность» — из `data` System Analyst (+ residency/
    # retention/encryption, если роль их дала).
    "data_section": ("data", "data_residency", "data_retention", "data_encryption"),
    # Интеграции (§5 spec.md) — из `integrations` System Analyst и Architect.
    "integrations": ("integrations",),
    # Архитектура (§9 spec.md): C4-компоненты и DFD — из `components` Architect.
    "components": ("components",),
    # CJM (cjm.md) — из ответа Designer: этапы, экраны, трения, доступность,
    # локализация, сводка (TRUST-0.4, долг D3).
    "cjm": ("user_flows", "screens", "friction_points", "accessibility", "localization", "cjm"),
    # --- рецепты секций brief.md (TRUST-0.2, долг D1) ---
    # Вопрос, который решаем, — из `problem_statement` Product Manager.
    "brief_question": ("problem_statement",),
    # Цель и граница scope — из `success_metric` и `out_of_scope` PM.
    "brief_goal": ("success_metric", "out_of_scope"),
    # Ограничения — из `constraints` PM.
    "brief_constraints": ("constraints",),
    # Контур — из `contour` Business Analyst.
    "brief_contour": ("contour",),
    # --- рецепты секций business-requirements.md (долг D1) ---
    # AS-IS / TO-BE — из одноимённых полей Business Analyst.
    "as_is": ("as_is",),
    "to_be": ("to_be",),
    # Персоны и контур в business-requirements.md (BA-03): BA-gate ищет их
    # там, а не только в personas.md/brief.md.
    "business_personas": ("personas",),
    "business_contour": ("contour",),
    # --- рецепты валидации (subagents) ---
    # Ответ fact-check → разделы «Итог»/«Находки» validation-report.md.
    "validation_fact_check": ("outputs",),
    # Ответ requirements-critic → «Противоречия»/«Что исправить в спеке».
    "validation_critic": ("findings",),
    # Находки fact-check → таблица hallucination-log.md.
    "hallucination": ("outputs",),
    # Privacy & Compliance Impact — из `scope.privacy_impact` Business Analyst.
    "privacy_impact": ("scope",),
}

#: Рецепты, которые читают ответы НЕСКОЛЬКИХ ролей: рецепт → список пар
#: «роль → владелец ответа в реестре».
#:
#: Реестр вопросов собирает вопросы Product Manager, Business Analyst,
#: System Analyst, а также Architect и Critic (D5): критик возвращал находки с
#: новыми вопросами, а диалог не видел, что уже спрошено. Список жил в писателе
#: (`QUESTION_SOURCES`), то есть вторая правда: контракт говорил, что рецепт
#: `questions` читает `open_questions`, но не говорил, у каких ролей. Обратная
#: проверка покрытия (F054) считала поле покрытым только у роли-владельца
#: артефакта — и объявляла поля `open_questions` мёртвыми, хотя рецепт их читает.
RECIPE_ROLE_SOURCES: dict[str, tuple[tuple[str, str], ...]] = {
    "questions": (
        ("product-manager", "Product Manager"),
        ("business-analyst", "Business Analyst"),
        ("system-analyst", "System Analyst"),
        ("architect", "Architect"),
        ("critic", "Critic"),
    ),
    # §5 spec.md собирается из интеграций двух ролей: System Analyst даёт
    # внешние системы (строки), Architect — направления и контракты (объекты).
    "integrations": (
        ("system-analyst", "System Analyst"),
        ("architect", "Architect"),
    ),
}

#: Рецепты, которые писатель умеет исполнить.
#:
#: Список отдельно от `RECIPE_FIELDS`, потому что «объявлен» и «умеет» —
#: разные вещи: рецепт может быть описан в контракте, но ещё не реализован.
IMPLEMENTED_RECIPES: frozenset[str] = frozenset(
    {
        "matrix",
        "spec",
        "questions",
        "kanban",
        # Вердикты гейтов: §«Гейты» в validation-report и та же таблица в
        # run-report — один источник (E2E-GATES-0.6).
        "gates",
        "gates_table",
        # Рецепты секций — все реализованы в `_apply_sections`.
        "scope",
        "acceptance_criteria",
        "adr",
        "data_section",
        "integrations",
        "components",
        "cjm",
        "brief_question",
        "brief_goal",
        "brief_constraints",
        "brief_contour",
        "as_is",
        "to_be",
        "business_personas",
        "business_contour",
        "validation_fact_check",
        "validation_critic",
        "hallucination",
        "privacy_impact",
    }
)


def is_known_recipe(name: str) -> bool:
    """Объявлен ли рецепт в реестре.

    Args:
        name: Имя рецепта.

    Returns:
        True, если рецепт описан в `RECIPE_FIELDS`.
    """

    return name in RECIPE_FIELDS


def is_implemented(name: str) -> bool:
    """Умеет ли писатель исполнить рецепт.

    Args:
        name: Имя рецепта.

    Returns:
        True, если обработчик рецепта существует в писателе.
    """

    return name in IMPLEMENTED_RECIPES


def recipe_problems(name: str) -> list[str]:
    """Проверить рецепт: объявлен ли и реализован ли.

    Args:
        name: Имя рецепта.

    Returns:
        Список проблем (пустой, если рецепт в порядке).
    """

    if not is_known_recipe(name):
        known = ", ".join(sorted(RECIPE_FIELDS))
        return [f"неизвестный рецепт «{name}» (объявлены: {known})"]
    if not is_implemented(name):
        return [
            f"рецепт «{name}» объявлен, но не реализован: "
            "писатель его пропустит, а файл останется шаблонным"
        ]
    return []
