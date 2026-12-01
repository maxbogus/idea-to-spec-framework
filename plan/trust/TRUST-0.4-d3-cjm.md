---
id: TRUST-0.4
title: "TRUST-0.4. D3: `cjm.md` из роли Designer"
type: subtask
status: ready
priority: P2
effort: 3
unit: hours
depends_on: [TRUST-0.1]
parent: TRUST
tags: [contract, collector, cjm, designer]
rice: {R: 6, I: 4, C: 0.8, score: 6.4}
meta:
  plan: plan/trust/README.md
  epic: TRUST
  finding: F049
acceptance_criteria:
  - "`cjm.md` собирается из `designer.user_flows`, `screens`, `friction_points`, `accessibility`, `localization`, `cjm`"
  - "роль Designer появляется в контракте артефактов — впервые её ответ достигает файла"
  - "`check_run` не считает `cjm.md` шаблоном на прогоне с ответом Designer"
  - "тест рецепта CJM: этапы, touchpoint, боль, доступность"
---

## Зачем

Роль Designer в контракте не встречается **ни разу**: все семь её полей
мертвы (F049). `cjm.md` остаётся шаблоном, хотя от него зависит пункт SA-08
(доступность touchpoint). Это самый крупный единичный долг покрытия — 7 полей.

## Что делаем

1. Рецепт `cjm`: строка на этап из `user_flows`, touchpoint из `screens`,
   «боль» из `friction_points`, пометки `accessibility` и `localization`.
2. `cjm` (сводка роли) — вводный абзац, а не отдельная таблица: она
   дублирует строки.
3. `presentation` (пакеты диаграмм) — в `run-report.md §«Пакеты диаграмм»`,
   а не в CJM: другой носитель.
4. Тест рецепта + `check_run` на прогоне с Designer.

## Границы

- Шаблон `templates/cjm.md` не переписывается: разделы под рецепт подходят.
- Этапы не сортируются «по смыслу»: порядок — из `user_flows`, иначе
  получается выдумка, которую нельзя проверить.
- `presentation` не входит в CJM (см. п. 3) — иначе долг D3 закрывается
  фиктивно, а поле остаётся без носителя.
