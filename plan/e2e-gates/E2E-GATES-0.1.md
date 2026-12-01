---
id: E2E-GATES-0.1
title: "E2E-GATES-0.1. Реестр рецептов сборщика и починка рецепта questions"
type: subtask
status: done
priority: P1
effort: 3
unit: hours
depends_on: []
parent: E2E-GATES
tags: [e2e, recipes, contracts]
rice: {R: 7, I: 4, C: 0.9, score: 6.3}
meta:
  plan: plan/e2e-gates/README.md
  epic: E2E-GATES
acceptance_criteria:
  - "scripts/idea_to_spec/recipes.py — единый источник правды: имя рецепта → поля ответа и признак «реализован»"
  - "check_artifact_contract.py падает на неизвестном рецепте и на объявленном, но не реализованном"
  - "рецепт questions реализован: open-questions.md пишется из open_questions ответов ролей, с дедупликацией"
  - "check_run на прогоне из ответов ролей не находит ни одной проблемы"
  - "make lint-py и make check зелёные"
---

## Зачем

Рецепт — способ собрать артефакт не из ответа одной роли. Имя рецепта объявлялось в контракте, но не сверялось ни с чем: писатель знал два частных обработчика, всё остальное молча пропускалось.

Измерено: `open-questions.md` объявлен с `recipe: questions` и десятью колонками, а писатель его не умеет (F045). Вопросы из ответов BA/PM/SA никогда не попадали в реестр, и ни один гейт этого не замечал: контракт проходил проверку, а файл оставался шаблонным.

## Что делаем

1. `scripts/idea_to_spec/recipes.py`: `RECIPE_FIELDS` (имя → поля), `IMPLEMENTED_RECIPES`, `is_known_recipe`, `is_implemented`, `recipe_problems`.
2. `check_artifact_contract.py`: неизвестный рецепт → проблема; объявленный, но не реализованный → проблема с понятным текстом.
3. Писатель: рецепт `questions` — объединение `open_questions` ролей (Product Manager → Business Analyst → System Analyst), дедупликация, тема выводится из текста вопроса.
4. Тесты: реестр, неизвестный рецепт, нереализованный рецепт, запись реестра, дедупликация.

## Границы

Формат ответа роли не меняется: `open_questions` остаётся массивом строк (это объявлено в `prompts/schemas.yaml`). Расширение промптов ролей и правка eval-кейсов — не в этой задаче.
