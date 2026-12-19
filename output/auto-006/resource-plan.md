# Resource Plan — auto-006

> `Доступно (ч)` — доступные часы роли; `Занято (ч)` — сумма оценок назначенных задач; `Разрыв` — `Занято − Доступно` (положительный — перегрузка).

## Skill & Capacity

| Роль | Навыки | Доступно (ч) | Занято (ч) | Разрыв | Требования | Задачи | Тип работ |
|---|---|---|---|---|---|---|---|
| backend | api, auth, sql | 120 | 128 | +8 (перегрузка) | FR-1, FR-2, FR-4, FR-6, FR-9, FR-11, FR-13 | T-1, T-3, T-4, T-5, T-6, T-8 | backend, security |
| data-engineer | python, data, ml | 96 | 76 | -20 (запас) | FR-5, FR-8, FR-12 | T-2, T-10, T-13 | data |
| frontend | ui, react | 80 | 56 | -24 (запас) | FR-3, FR-7, FR-10 | T-7, T-11, T-12 | frontend |
| architect | architecture, security | 40 | 32 | -8 (запас) | FR-6 | T-9 | security |

> Перегрузка backend (+8 ч) — предмет решения PM: часть T-8 (security) можно передать architect/security. Оценки — допущение, baseline не задан.
