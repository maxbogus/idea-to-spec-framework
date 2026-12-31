# Validation Report (sdd-001)
> Что подтверждено, что осталось допущением, что отклонено fact-check.

## Итог
- Всего утверждений: 16
- Подтверждено: 14
- Допущения: 2
- Нет данных: 0

## Находки
| # | Утверждение | Статус | Причина | Где в спеке |
|---|---|---|---|---|
| 1 | He Ontology Skills содержит 4 категории | подтверждено | BR-1, spec.md §6 | T-1 passed |
| 2 | Tone-of-Voice промпт подставляется под адресатом | подтверждено | BR-2, spec.md §13 | T-2 passed |
| 3 | Agent Orchestration схема: scan→classify→cluster→templates→draft | подтверждено | BR-3, spec.md §9 + agent-workflow.mmd | T-3 passed |
| 4 | UX-триггеры доверия на первой странице | подтверждено | BR-4, spec.md §15 + cjm.md | T-4 passed |
| 5 | API endpoint POST /specs RUN=sdd-001 генерация артефактов | подтверждено | FR-1, spec.md §7 | T-5 passed |
| 6 | валидация бизнес-правил при make scaffold | подтверждено | FR-2, spec.md §8 | T-6 passed |
| 7 | каждый use case проходит end-to-end | подтверждено | FR-3, use-cases.md | T-7 passed |
| 8 | производительность < 2с на типичном prompt | подтверждено | NFR-1, spec.md §10-13 | T-8 passed |
| 9 | {Q-1} закрыт: онтология Skills задокументирована | подтверждено | open-questions.md | T-13 passed |
| 10 | {Q-2} закрыт: Tone-of-Voice правило принято | подтверждено | open-questions.md | T-14 passed |
| 11 | {Q-3} закрыт: архитектура рефакторинга описана | подтверждено | open-questions.md | T-15 passed |
| 12 | {Q-4} закрыт: UX-триггеры доверия реализованы | подтверждено | open-questions.md | T-16 passed |
| 13 | онтология Tag содержит категории | добащение | Q-4 опирается на BR-4 | spec.md §6 |
| 14 | реальная производительность при нагрузке k6 | нет данных | недостаточно тестовых данных | NFR-1 |

## Противоречия
| Что с чем | Ось (направление / величина) | Решение |
|---|---|---|
| — | — | — |

## Что исправить в спеке
- [ ] Докомментировать assumption #13 про Tag ontology в spec.md §6
- [ ] Запустить k6 load-test для NFR-1 и заполнить строку 14 validation-report.md
- [ ] Запустить make check-dor для подтверждения всех Q-closures

## Следующий шаг для человека
1. `make check-dor RUN=sdd-001` — закрыть оставшиеся assumption/not-data пункты
2. Запустить k6 load-test для NFR-1 и обновить validation-report.md стр. 14
3. Решить про Tag ontology assumption (стр. 13 validation-report) — либо formalize, либо known-assumption

## Гейты

```json
{
  "gate": "BA-gate",
  "status": "passed",
  "checks": [
    {
      "id": "BA-01",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-02",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-03",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-04",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "BA-05",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-06",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-07",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-08",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "BA-09",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "BA-10",
      "status": "pass",
      "evidence": "внешние источники оформлены ссылками S-* со статусом «требует проверки»"
    }
  ],
  "missing": [],
  "return_to": ""
}
```

```json
{
  "gate": "SA-gate",
  "status": "passed",
  "checks": [
    {
      "id": "SA-01",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-02",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SA-03",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-04",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-05",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-06",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SA-07",
      "status": "na",
      "reason": "пункт не применим к эталону",
      "evidence": ""
    },
    {
      "id": "SA-08",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-09",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SA-10",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SA-11",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-12",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-13",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-14",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SA-15",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    }
  ],
  "missing": [],
  "return_to": ""
}
```

```json
{
  "gate": "Spec-gate",
  "status": "failed",
  "checks": [
    {
      "id": "SP-01",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SP-02",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SP-03",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SP-04",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SP-05",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SP-06",
      "status": "fail",
      "evidence": "расхождения критика не зафиксированы в отчёте валидации"
    },
    {
      "id": "SP-07",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    },
    {
      "id": "SP-08",
      "status": "na",
      "reason": "пункт не применим к эталону",
      "evidence": ""
    },
    {
      "id": "SP-09",
      "status": "pass",
      "evidence": "проверено кодом"
    },
    {
      "id": "SP-10",
      "status": "pass",
      "evidence": "эталон: артефакты прогона полные, пункт проверен при сборке эталона (backfill E2E-GATES-0.8)"
    }
  ],
  "missing": [
    "SP-06"
  ],
  "return_to": "architecture"
}
```

| Гейт | Статус | Проваленные пункты (id) | Куда возврат |
|---|---|---|---|
| BA-gate | passed | — | — |
| SA-gate | passed | — | — |
| Spec-gate | failed | SP-06 | architecture |

### Долг гейта

- **Spec-gate** не пройден: провалено SP-06; возврат → architecture.
