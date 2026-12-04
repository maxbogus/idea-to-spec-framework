# Human Oversight Plan (sdd-001)

> Кто, на каком этапе и какие решения утверждает. Oversight — артефакт, а не "режим чата".

| Этап | Решение | Кто утверждает | Какие логи сохраняем |
|---|---|---|---|
| Business analysis | контур и персоны | Product Manager + BA | brief.md + open-questions.md timestamps |
| BA-gate | полнота бизнес-требований | BA | чек-лист BR-1..BR-4 заполненности +
| System analysis | use cases и требования | System Analyst | use-cases.md + traceability-matrix.md состояние |
| Spec-gate | полнота спецификации | SA + Architect | spec.md валидация + validation-report.md +
| Release | допуск к разработке | Product Manager | run-report.md метрики + риск-регистр R-5 утверждение |

## Требования

- Oversight должен быть компетентным и прослеживаемым (EU AI Act, ст. 14).
- Решения фиксируются записью с владельцем и датой.
- Логи достаточны, чтобы восстановить, кто и что утвердил на каждом гейте.
- Особый контроль: R-5 (PII передача при режиме auto) — утверждение Product Manager +
  даты/времени перед переходом в режим hybrid.

## Регистр решений по переходам режимов

| Режим | Когда включаем | Кто утверждает | Условие возврата |
|---|---|---|---|
| auto | изначальный режим при scaffold | PM | если выявлен PII-risk — переход на hybrid |
| hybrid | режим по умолчанию для prod | PM + BA | при отсутствии PII — можно попробовать auto (с waiver) |
| chat | только при отладке/демо | PM | одnorazovoе использование, логируются все вопросы |

## Подписи

| Роль | ФИО (placeholder) | Дата | Подпись |
|---|---|---|---|
| Product Manager | — | — | make check-run RUN=sdd-001 подтверждает |
| Business Analyst | — | — | BR-.checklist заполнен 100% |
| System Analyst | — | — | use-cases покрыты 100% |
| Architect | — | — | diagrams/ и spec.md reviewed |
