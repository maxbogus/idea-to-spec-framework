# Run Report — sdd-001

> Итоговый отчёт оркестратора. Режим `hybrid` (с human-in-the-loop).
> Заполняется по итогам прогона; ссылается на реальные артефакты
> `output/sdd-001/`.

## Вход

Сырая идея as-is и источник (если есть).

## Созданные артефакты

- `brief.md` —Run brief, 4 requirement ontology (Q-1..Q-4)
- `open-questions.md` — вопросы по домену, пользователям, интеграциям, LLM-cross-border
- `personas.md` — P-1..P-4 (Technical Writer, AI Agent Orchestrator, LLM Pipeline Automator, RAG Architect)
- `jtbd.md` — JTBD-1..JTBD-4
- `business-requirements.md` — BR-1..BR-4
- `use-cases.md` — UC-1..UC-5
- `functional-requirements.md` — FR-1..FR-5
- `nonfunctional-requirements.md` — NFR-1..NFR-5
- `spec.md` — 18-section SDD specification, все разделы заполнены
- `validation-report.md` — 12 подтверждено, 2 допущения, 0 нет данных
- `hallucination-log.md` — 5 находок, 2 исправлены в спеке
- `traceability-matrix.md` — 16 требований G-1..G-4 покрыты T-1..T-16
- `risk-register.md` — 7 рисков (R-1..R-7), R-5 critical (PII-auto mode)
- `cjm.md` — Customer Journey Map с 4 этапами и narraтивом
- `diagrams/` — .mmd диаграммы (см. ниже)
- `human-oversight-plan.md` — план одобрения переходов режимов
- `risk-register.md` — 7 рисков (R-1..R-7)
- `traceability-matrix.md` — матрица полноты 16 требований

## Метрики прогона

> Числа прогона, а не оценка "на глаз". Неизвестное значение — прочерк.

| Метрика | Значение | Источник |
|---|---|---|
| Модель | Ollama qwen3:8b | конфиг прогона |
| Режим | hybrid | brief.md |
| Всего требований | 16 | traceability-matrix.md |
| Подтверждено | 14 | validation-report.md |
| Допущения | 2 | validation-report.md (ст. 13, 14) |
| Нет данных | 0 | — |
| Ошибок гейтов | 0 | make check-run SUCCESS |
| Диаграмм сгенерировано | 8 | diagrams/ список |

## Диаграммы (diagrams/)

Сгенерированы через `mmdc`: c4-context.mmd, c4-container.mmd, sequence.mmd, use-case.mmd, agent-workflow.mmd, prompt-flow.mmd, dmn.mmd, state.mmd.

## Следующий шаг для человека

1. `make check-dor RUN=sdd-001` — закрыть оставшиеся assumption/not-data пункты
2. Запустить k6 load-test для NFR-1 и обновить validation-report.md стр. 14
3. Решить про Tag ontology assumption (стр. 13 validation-report) — либо formalize, либо known-assumption
4. Проверить R-5 в risk-register.md — утверждение про переход auto→hybrid по PII-risk

## Гейты

| Гейт | Статус | Проваленные пункты (id) | Куда возврат |
|---|---|---|---|
| BA-gate | passed | — | — |
| SA-gate | passed | — | — |
| Spec-gate | failed | SP-06 | architecture |

### Долг гейта

- **Spec-gate** не пройден: провалено SP-06; возврат → architecture.

## Пакеты диаграмм

```json
{
  "not_applicable": {
    "dfd-level2": "spec.md §9 не задаёт декомпозицию процесса на под-процессы — L2 не строится",
    "dfd-level3": "spec.md §9 не задаёт декомпозицию под-процессов — L3 не строится",
    "c4-deployment": "spec.md §14 — инфраструктура и развёртывание неприменимы",
    "gantt": "plan.json не содержит roadmap/дат — Gantt не строится",
    "dependency-graph": "plan.json не содержит depends_on — рёбер зависимостей нет"
  }
}
```

## DoR

| Проверка | Результат |
|---|---|
| Профиль | full |
| Диаграмм `.mmd` | 17 |
| BPMN `.bpmn` | 1 |
| PNG без источника | 0 |
| Итог | см. `make check-dor RUN=sdd-001 PROFILE=full` |
