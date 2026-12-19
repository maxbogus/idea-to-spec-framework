# Human Oversight Plan — auto-006

> Кто, на каком этапе и какие решения утверждает. Oversight — артефакт, а не «режим чата».

| Этап | Решение | Кто утверждает | Какие логи сохраняем |
|---|---|---|---|
| Intake | контур и гипотеза режима | Product Manager | brief.md, open-questions.md |
| Business analysis | персоны, JTBD, бизнес-требования | Product Manager + Business Analyst | persona.md, jtbd.md, business-requirements.md |
| BA-gate | полнота бизнес-требований | Business Analyst | validation-report.md §Гейты |
| System analysis | use cases и требования | System Analyst | use-cases.md, functional-requirements.md, nonfunctional-requirements.md |
| SA-gate | полнота системных требований | System Analyst | validation-report.md §Гейты |
| Architecture | архитектурные решения (ADR) | Architect | spec.md §10 |
| Spec-gate | полнота спецификации и трассируемость | System Analyst + Architect | validation-report.md §Гейты |
| Plan | план, риски, RACI | Project Manager | plan.json, risk-register.md, raci-matrix.md |
| Release | допуск к разработке | Product Manager | run-report.md |

## Требования

- Oversight компетентный и прослеживаемый: решения фиксируются записью с владельцем и датой.
- Логи достаточны, чтобы восстановить, кто и что утвердил.
- Финальное решение по приоритету всегда за человеком (FR-2, FR-11).
