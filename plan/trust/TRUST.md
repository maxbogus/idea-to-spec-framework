---
id: TRUST
title: "TRUST. Покрытие полей: 19/66 → 28/66 и порог в гейте"
type: epic
status: ready
priority: P1
effort: 10
unit: hours
depends_on: []
parent: ""
tags: [contract, coverage, collector]
rice: {R: 8, I: 4, C: 0.85, score: 2.7}
meta:
  plan: plan/trust/README.md
  epic: TRUST
acceptance_criteria:
  - "все дочерние задачи TRUST-0.1 … TRUST-0.5 в статусе done или archived"
  - "`check-artifact-contract` печатает покрытие и падает ниже порога"
  - "долгов в `dropped_fields` 17 вместо 22 (D1, D2, D3, D5 закрыты)"
  - "7 эталонных прогонов проходят `check_run`, ни один артефакт сборщика не шаблонный"
---

## Зачем

Клейм «проверяемая спецификация» держится на одном числе: сколько полей ответа
ролей доходит до артефактов. Измерено 19 из 66 покрыто, 47 не покрыто, из них
22 объявлены долгом с причиной. Долг объявлен — носителя нет.

Score эпика ниже суммы детей намеренно: та же формула `R*I*C/E`, где E — весь
поток.

## Что делаем

Метрика с порогом (TRUST-0.1), затем носители: `brief.md` (TRUST-0.2),
`spec.md §5/§9` (TRUST-0.3), `cjm.md` из Designer (TRUST-0.4),
`open-questions.md` (TRUST-0.5). Обоснования — `plan/trust/README.md`.

## Границы

Это остаток бывшего «слоя D»: 22 поля, а не 27 — D4 закрыт копией ответа роли
(F061), D5 сократился с 3 до 2. `TRUST-0.4` — единственная карточка, где роль
Designer впервые получает артефакт.
