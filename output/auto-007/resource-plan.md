# Resource Plan

> Ресурсное планирование: Skill & Capacity matrix и покрытие требований.
> `Доступно (ч)` — доступные часы роли; `Занято (ч)` — сумма оценок
> назначенных задач; `Разрыв` — `Занято − Доступно` (положительный — перегрузка,
> отрицательный — запас). Колонки `Требования` / `Задачи` / `Тип работ`
> показывают, какие роли нужны под требования и какой это тип работ.

## Skill & Capacity

| Роль | Навыки | Доступно (ч) | Занято (ч) | Разрыв | Требования | Задачи | Тип работ |
|---|---|---|---|---|---|---|---|
| data-analyst | data-analysis; sql; python | 80 | 40 | 0 | FR-1; BR-1 | T-1 | data |
| data-engineer | data-engineering; sql; python | 80 | 40 | 0 | FR-2; BR-2 | T-2 | data |
| data-scientist | machine-learning; python; statistics | 80 | 40 | 0 | FR-3; BR-3 | T-3 | data |

> Per-requirement разрез («требование → тип работ → требуемая роль → задача»)
> машинно выводится из `plan.json`: `tasks[].requirement_refs` +
> `tasks[].required_role` + `tasks[].work_type`. Здесь — сводка по ролям.