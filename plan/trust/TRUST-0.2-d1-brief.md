---
id: TRUST-0.2
title: "TRUST-0.2. D1: `brief.md` собирается из ответов PM и BA"
type: subtask
status: ready
priority: P1
effort: 2
unit: hours
depends_on: [TRUST-0.1]
parent: TRUST
tags: [contract, collector, brief]
rice: {R: 8, I: 4, C: 0.85, score: 13.6}
meta:
  plan: plan/trust/README.md
  epic: TRUST
  finding: F050
acceptance_criteria:
  - "`brief.md` объявлен в контракте артефактов (`template: brief-template.md`, `producer: collector`) — сейчас его там нет, поэтому проверка заполненности его не видит"
  - "`brief.md`: вопрос, метрика успеха, ограничения, граница scope — из `product-manager`"
  - "`brief.md`: as-is, to-be, контур — из `business-analyst`"
  - "`templates/brief-template.md` не меняет структуру: разделы получают данные"
  - "`check_run output/auto-001` не считает `brief.md` шаблоном"
  - "7 полей сняты из `dropped_fields`; `check-artifact-contract` зелёный"
---

## Зачем

`brief.md` побайтово совпадает с шаблоном (F050), хотя от него зависят три
пункта BA-гейта: BA-01 (problem statement), BA-02 (success metric),
BA-08 (ограничения). Гейт спрашивает модель о том, чего в артефакте нет —
и получает ложный провал или ложное подтверждение.

Семь полей уже объявлены долгом D1 в контракте, с причиной и носителем.
Но носителя-файла в контракте **нет** (F066): `brief.md` создаёт `scaffold-run.sh`
из `templates/brief-template.md`, а в `artifacts:` контракта записи для него
не существует. Поэтому проверка заполненности (`producer: collector`) его
сегодня не видит вообще — это первая часть задачи.

## Что делаем

1. Объявить артефакт `brief.md` в `artifacts:` (`template:
   brief-template.md`, `producer: collector`) — без объявления его не
   проверяет ни заполненность, ни покрытие полей.
2. Рецепт ячейки для каждого раздела `brief.md`: `problem_statement`,
   `success_metric`, `constraints`, `out_of_scope` (PM), `as_is`, `to_be`,
   `contour` (BA).
3. Проверка, что рецепты читают ровно объявленные поля: `dropped_fields`
   для них удаляются, `check-artifact-contract` это подтверждает — объявление
   закрытого долга он считает ошибкой.
4. Тест: шаблон без данных остаётся шаблоном (проверка `producer: collector`
   срабатывает), а с ответом роли — заполняется.

## Границы

- Пустое поле ответа роли — не повод выдумывать: раздел остаётся с пометкой
  «нет данных», как в `fact-check`. Это не «шаблон» и не должно ронять гейт.
- Структура `brief.md` (разделы, порядок) не меняется: на неё ссылаются
  пункты гейта.
