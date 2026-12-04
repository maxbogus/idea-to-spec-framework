# Risk Register (sdd-001)

> Риск = Likelihood × Impact. Шкала: low / med / high.

| ID | Риск | Likelihood | Impact | Risk | Владелец | Мера контроля |
|---|---|---|---|---|---|---|
| R-1 | Утечка PII через LLM-вывод | med | high | high | SA | BR-2: системный промпт подменяет "сырой" вывод; make check-dor |
| R-2 | Некорректная классификация навыков (Skill Taxonomy) | low | med | med | BA | Q-1: онтология Skills задокументирована; make check-dor |
| R-3 | Галлюцинации в ответе LLM | high | high | high | Architect | BR-2 + prompt-flow.mmd; hallucination-log.md |
| R-4 | Нарушение тон-оф-voice (BR-2) | med | med | med | Designer | CJM этап 4 + BR-2 проверка |
| R-5 | Передача данных за границы LLM при режиме auto | high | high | critical | PM | ⚠ режим auto флагрован как high-risk; переход на hybrid |
| R-6 | Неполнота онтологии Tag | low | low | low | BA | make check-dor + Q-4: UX-триггеры доверия |
| R-7 | OOM при генерации больших объемов | med | med | med | Architect | снижение batch-размера; make check-full |
| R-8 | SLA violation внешнего API (если подключим) | low | high | high | SA | fallback на локальный Ollama (ADR-1) |

## Классификация

- Регуляторный риск (GDPR / AI Act / ГОСТ): R-1, R-5
- Риск данных (персональные, утечка): R-1, R-6
- Риск интеграций (внешние API, платежи): R-8
- Риск галлюцинаций (непроверенные факты): R-3
- Риск сроков и бюджета: R-7

> *R-5 (авто-режим PII)* — самыйcritical риск; рекомендация использовать hybrid режим
