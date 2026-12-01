---
id: E2E-GATES-0.7
title: "E2E-GATES-0.7. Мок вердиктов и сквозные тесты гейта"
type: subtask
status: ready
priority: P1
effort: 2
unit: hours
depends_on: ['E2E-GATES-0.6']
parent: E2E-GATES
tags: [gates, tests]
rice: {R: 7, I: 4, C: 0.9, score: 6.3}
meta:
  plan: plan/e2e-gates/README.md
  epic: E2E-GATES
acceptance_criteria:
  - "mock_provider отдаёт вердикты по всем 34 пунктам, собирая их из gate-checklists.yaml"
  - "тест: прогон с вердиктами проходит check_run и check_gate"
  - "тест: гейт-печать (passed при провале) ловится check_run"
  - "тест: na в missing ловится check_run"
  - "make e2e зелёный"
---

## Зачем

Сквозной прогон без производителя вердиктов проходил вхолостую: гейты не проверялись, и тест этого не замечал.

Негативные тесты — главная ценность: без них «гейт-печать» снова станет незаметной.

## Что делаем

1. `mock_provider`: вердикты по чеклисту (как `_gate_answer` в eval) + «испорченный» вариант для негативных тестов.
2. `tests/test_e2e_pipeline.py`: позитив и три негатива.

## Границы

Мок не повторяет логику проверки: он отдаёт заведомо корректный вердикт, чтобы тест проверял сборщик, а не мок.
