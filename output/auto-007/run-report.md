# Run Report — <run-id>

> Итоговый отчёт оркестратора. Режим `auto` (без human-in-the-loop).
> Заполняется по итогам прогона; ссылается на реальные артефакты
> `output/<run-id>/`.

## Вход

Сырая идея as-is и источник (если есть).

## Созданные артефакты

- `brief.md`, `open-questions.md`
- `personas.md`, `jtbd.md`, `business-requirements.md`
- `use-cases.md`, `functional-requirements.md`, `nonfunctional-requirements.md`
- `spec.md`
- `validation-report.md`, `hallucination-log.md`
- `traceability-matrix.md`, `risk-register.md`, `human-oversight-plan.md`
- `cjm.md`
- `diagrams/` (`.mmd` + `.bpmn` + PNG при рендере)

## Метрики прогона

> Числа прогона, а не оценка «на глаз». Неизвестное значение — прочерк;
> `make analytics RUN=<run-id>` собирает сводку из этой таблицы.

| Метрика | Значение | Источник |
|---|---|---|
| Модель | qwen3:8b | конфиг прогона |
| Версия промпта | 853fedc53ef9 | git |
| Скилы | analyze-data, collect-sources, define-acceptance, detect-contradictions, diagram-generation, mock-respondents, quantify-nfr, record-decision | handout-index |
| Токены (вход) | 78292 | usage модели |
| Токены (выход) | 11304 | usage модели |
| Стоимость | 0 | прайс модели (локальная — 0) |
| Уточнения | 7 | open-questions.md |
| Длительность | 583.4 | лог прогона, секунды |
| Успех | да | гейты |

## Гейты

| Гейт | Статус | Проваленные пункты (id) | Куда возврат |
|---|---|---|---|
| BA-gate |  |  |  |
| SA-gate |  |  |  |
| Spec-gate |  |  |  |

## Пакеты диаграмм

> Заполняется по факту: какие паки включены и почему. Пак без источника в
> `spec.md` — дефект, а не «на всякий случай».
>
> Наличие файла не доказывает диаграмму: `scaffold` копирует все шаблоны.
> Неприменимые диаграммы объявляются явно — JSON-блок ниже (`диаграмма:
> причина`). Пустышка (файл, совпадающий с `templates/`) считается
> отсутствующей. Проверка — `make check-dor RUN=<run-id>`.

| Пак | Включён | Источник (`spec.md`) | Диаграммы |
|---|---|---|---|
| base | да | §2, §6, §9 | use-case, sequence, c4-context, c4-container, cjm |
| extended |  | §6, §9 | er, dfd-*, c4-*, bpmn, activity, gantt |
| behavior |  | §18 | state |
| domain |  | §11 | domain-map, event-storming |
| process |  | §15, §16 | dmn, sipoc |
| ux |  | §17 | service-blueprint |
| data |  | §12 | data-lineage |
| ai |  | §13 | rag-pipeline, vector-schema, agent-workflow, prompt-flow, feedback-loop |
| infra |  | §14 | network-topology, iac |
| architecture |  | §9 | c4-code |

```json
{
  "not_applicable": {
    "er": "сущности не определены — spec.md §6/§9 («не определено — допущение»)",
    "dfd-level2": "процессы §9 линейны и не требуют декомпозиции на под-процессы",
    "dfd-level3": "декомпозиция под-процессов не требуется — процессы §9 описаны 3 шагами",
    "c4-deployment": "зоны доверия и развёртывание не заданы — spec.md §14 не заполнен"
  }
}
```

## DoR

> `make check-dor RUN=<run-id> PROFILE=<profile> [STRICT=1]`.

| Проверка | Результат |
|---|---|
| Профиль |  |
| Диаграмм `.mmd` |  |
| BPMN `.bpmn` |  |
| PNG без источника |  |
| Итог |  |

## Что подтверждено

- факт с источником (`[факт]`, ссылка).

## Что осталось допущением

- допущение (`[допущение]`) и почему не подтверждено.

## Compliance & Security Check

> Блок не «для галочки»: пока здесь есть незакрытые пункты, спецификация
> не готова к передаче в разработку — в ней могут быть скрытые
> регуляторные требования, которые никто не проверил.

- [ ] Триггеры регуляторики (GDPR / 152-ФЗ / PIPL / HIPAA) проверены и
      отражены в `spec.md §6`
- [ ] Accessibility (WCAG 2.1 AA) учтена в NFR
- [ ] Для всех FR с `risk: high` прописаны BDD-критерии и mitigations
- [ ] Импортозамещение / локализация стека проверена (для контуров РФ / КНР)

## Главный вывод прогона

Один-два абзаца: что показал прогон, где разрыв.

## Следующий шаг для человека

1. Что валидировать первым.
2. Что закрыть до Spec-gate.

## Журнал стадий

| Этап | Роль | Токены (вход) | Токены (выход) | Секунды |
|---|---|---|---|---|
| intake | orchestrator | 6409 | 185 | 12.0 |
| business | product-manager | 5885 | 1154 | 51.6 |
| business | business-analyst | 6170 | 1168 | 54.3 |
| design_sketch | designer | 6289 | 1078 | 51.8 |
| system | system-analyst | 10570 | 1942 | 104.8 |
| architecture | architect | 6730 | 1054 | 52.3 |
| validation | fact-check | 9502 | 528 | 32.9 |
| validation | critic | 9751 | 1124 | 62.6 |
| plan | project-manager | 11186 | 1740 | 97.8 |
| design_cjm | designer | 5800 | 1331 | 63.2 |

## Итерации и повторы

| Гейт | Попытка | Статус | Проваленные пункты | Куда возврат |
|---|---|---|---|---|
| BA-gate | 1 | passed | — | — |
| SA-gate | 1 | passed | — | — |
| Spec-gate | 1 | passed | — | — |
