# Traceability Matrix — auto-006

> Связь: бизнес-цель → требование → спецификация → критерий приёмки → тест/компонент → задача → коммит/тест → статус.

| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент | Задача (T-*) | Коммит / тест | Статус |
|---|---|---|---|---|---|---|---|
| G-1 | BR-1 | FR-1 | AC-1 | backend/ranking | T-1 | | draft |
| G-1 | BR-1 | FR-9 | AC-17 | backend/portfolio | T-4 | | draft |
| G-2 | BR-2 | FR-2 | AC-3 | backend/explanation | T-5 | | draft |
| G-2 | BR-2 | FR-11 | AC-21 | backend/decision-log | T-6 | | draft |
| G-2 | BR-3 | FR-3 | AC-5 | frontend/card | T-7 | | draft |
| G-2 | BR-4 | FR-4 | AC-7 | backend/aggregation | T-8 | | draft |
| G-2 | BR-9 | FR-10 | AC-19 | frontend/card | T-12 | | draft |
| G-3 | BR-5 | FR-5 | AC-9 | data/start-rec | T-10 | | draft |
| G-4 | BR-6 | FR-6 | AC-11 | backend/tenant | T-9 | | draft |
| G-5 | BR-7 | FR-7 | AC-13 | frontend/goals | T-11 | | draft |
| G-6 | BR-8 | FR-8 | AC-15 | backend/region-effect | T-2 | | draft |
| G-6 | BR-8 | FR-12 | AC-23 | data/external | T-13 | | draft |
| G-7 | BR-10 | FR-13 | AC-25 | backend/ranking | T-3 | | draft |
| G-2 | NFR-1 | NFR-1 | — | perf | T-1 | | draft |
| G-4 | NFR-2 | NFR-2 | — | security | T-9 | | draft |
| G-2 | NFR-3 | NFR-3 | — | security | T-8 | | draft |
| G-2 | NFR-4 | NFR-4 | — | accessibility | T-7 | | draft |
| G-2 | NFR-5 | NFR-5 | — | reliability | T-1 | | draft |
| G-4 | NFR-6 | NFR-6 | — | compliance | T-9 | | draft |
| G-7 | NFR-7 | NFR-7 | — | localization | T-11 | | draft |

## Проверка полноты

- [x] у каждого требования есть бизнес-цель
- [x] у каждого требования есть критерий приёмки
- [x] у каждого требования есть адресат (компонент или тест)
- [x] у каждого требования есть задача (`T-*`) и статус покрытия
