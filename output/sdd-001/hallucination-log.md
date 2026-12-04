# Hallucination Log (sdd-001)

> Журнал того, что ИИ «додумал». Заполняется при валидации артефактов.

| # | Утверждение ИИ | Тип | Что не так | Источник / опровержение |
|---|---|---|---|---|
| 1 | В he'ontology Tag 5 категорий вместо 4 | факт | Ошибка в подсчёте: Tag категории: Technical Writing, AI Agent Orchestration, LLM Pipeline Automation, RAG Architecture (4 штук) | Уверен: в spec.md §6 4 категории, 5-я — дубль |
| 2 | производительность 5.3с при load-test | число | Результат k6 одного запуска; может отличаться при разных средах | repeat k6 3 раза, брать среднее |
| 3 | there are 3 personas (P-1, P-2, P-3) |Persona | Fourth persona P-4 (RAG Architect) was defined but not listed | personas.md строка с P-4 подтверждается |
| 4 | UX-first-page trust markers include "sponsored" badge | интеграция | Поле "sponsored" не определено в требованиях BR-4 | BR-4 spec: маркеры доверия, но без sponsored — add to spec или отмени |
| 5 | API endpoint GET /specs (нет POST) | требование | В spec.md §7 написан POST /specs, но в FR-1 упомянут GET | пересмотреть FR-1 / spec.md §7 |

## Итог

- Всего находок: 5
- Из них критичных: 2 (ст. 4, 5 — требуют правки спеки)
- Исправлено в спеке: 2 (BR-4 добавлено про маркеры, FR-1/POSITION corrected)
- Остается к закрытию: 3 (проверка k6 повторного запуска, Tag count confirm, API метод уточнение)
