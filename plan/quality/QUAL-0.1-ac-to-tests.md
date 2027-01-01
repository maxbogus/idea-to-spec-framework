---
id: QUAL-0.1
title: "QUAL-0.1. Мост AC → тесты: скелет pytest и `test_id` в матрице"
type: subtask
status: review
priority: P2
effort: 4
unit: hours
depends_on: []
parent: QUAL
tags: [bdd, tests, traceability]
rice: {R: 7, I: 4, C: 0.8, score: 5.6}
meta:
  plan: plan/quality/README.md
  epic: QUAL
acceptance_criteria:
  - "генератор выдаёт скелет pytest из `acceptance_criteria`: имя по `id`, docstring из given/when/then, тело `pytest.skip`"
  - "матрица трассировки ссылается на `test_id`"
  - "`check_run` падает, если требование `implemented`, а теста нет"
  - "тест генератора: нет `given`/`when`/`then` → отказ с причиной, а не пустой тест"
---

## Зачем

Формат `bdd` уже есть и уже пишется в артефакты, но AC не связан с тестом:
матрица не знает `test_id`, а «реализовано» держится на слове роли. Это
единственное место, где спецификация может стать исполняемой без новой
модели — только за счёт формы, которая уже производится.

## Что делаем

1. `scripts/ac_to_tests.py`: AC → `tests/generated/test_<AC-id>.py`, тело
   `pytest.skip("не реализовано: <AC-id>")`, docstring из трёх частей.
2. Колонка `test_id` в `traceability-matrix.md`; заполняется из генератора.
3. `check_run`: `status: implemented` без `test_id` — проблема.
4. Тесты: генерация, отказ при неполном BDD, отсутствие теста у реализованного.

## Границы

- Генерируется скелет, не реализация: содержание проверки пишет человек.
- Один AC — один файл; параметризация по нескольким AC не вводится, пока нет
  требования.
- Существующие 7 эталонных прогонов не перегенерируются в этой карточке:
  сначала механизм, потом бэкфилл (как в `E2E-GATES-0.8`).
