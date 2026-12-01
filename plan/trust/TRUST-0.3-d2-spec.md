---
id: TRUST-0.3
title: "TRUST-0.3. D2: `spec.md §5` и `§9` получают носителя"
type: subtask
status: ready
priority: P1
effort: 2.5
unit: hours
depends_on: [TRUST-0.1]
parent: TRUST
tags: [contract, collector, spec]
rice: {R: 8, I: 4, C: 0.85, score: 10.9}
meta:
  plan: plan/trust/README.md
  epic: TRUST
  finding: F051
acceptance_criteria:
  - "`spec.md §5` (интеграции) заполняется из `system-analyst.integrations`"
  - "`spec.md §9` (источник C4 и DFD) заполняется из `architect.components`"
  - "на `output/auto-001` §5 и §9 не пустые"
  - "`architect.integrations`, `observability`, `risk_controls` и `system-analyst.spec` либо получают носителя, либо остаются объявленным долгом"
---

## Зачем

`SA.integrations = ["сервис синхронизации"]` есть в ответе роли, а
`spec.md §5` — пустая таблица (F051). `Architect.components` не используется
вовсе, поэтому §9 (C4 и DFD) остаётся шаблоном (F052). От §5 зависит пункт
SA-04: гейт спрашивает про интеграции, которых в спецификации нет.

Ручной прогон `auto-005` показывает, что раздел **может** быть заполнен —
механизма нет, а не данных.

## Что делаем

1. Секция `spec`-рецепта: `§5` из `system-analyst.integrations`.
2. `§9`: C4 — из `architect.components`, DFD — производная от компонентов
   и интеграций (узлы из ID, как требует соглашение о диаграммах).
3. Решение по четырём полям Architect: `integrations`/`observability`/
   `risk_controls` — либо раздел в §9, либо остаются долгом с новой причиной.
   `system-analyst.spec` (черновик спецификации) — в §1–§4, если черновик
   не дублирует поля.
4. Тест: прогон с ответом Architect даёт непустые §9.

## Границы

- Диаграммы не перерисовываются: `.mmd` остаётся производной, меняется
  только источник узлов.
- Если `architect.spec`-черновик конфликтует с полями SA — приоритет
  у полей: черновик может быть длиннее и неструктурированным.
