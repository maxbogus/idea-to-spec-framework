# Traceability Matrix (sdd-001)

> Связь: бизнес-цель → требование → спецификация → критерий приёмки →
> тест/компонент → задача → коммит/тест → статус. Требование без адресата и
> без задачи — недозрелое.

| Бизнес-цель | Требование | Спецификация | Критерий приёмки | Тест / компонент | Задача (T-*) | Коммит / тест | Статус |
|---|---|---|---|---|---|---|---|
| G-1 | BR-1 | spec.md §6 | AC-1: онтология Skills/Tag содержит категории Technical Writing, AI Agent Orchestration, LLM Pipeline Automation, RAG Architecture | Проверка импорта онтологии | T-1 | make check-links REPO=./sdd-001 | draft |
| G-1 | BR-2 | spec.md §13 | AC-2: системный промпт подменяет "сырой" LLM-вывод под адресатом | ручной ревью prompt-flow | T-2 | verification script | draft |
| G-1 | BR-3 | spec.md §9 + agent-workflow.mmd | AC-3: схема агента/субагента (сканирование→классификация→кластеризация→шаблоны→черновики) | BPMN-валидация | T-3 | BPMN-лinter | draft |
| G-1 | BR-4 | spec.md §15 + dmn.mmd + cjm.md | AC-4: UX-триггеры доверия: визуальные маркеры, неявная рекомендация, релевантность | UI-тест + eyeball-ревью | T-4 | make check-run | draft |
| G-2 | FR-1 | spec.md §7 | AC-5: API endpoint POST /specs RUN=sdd-001 генерация артефактов | unit-тест генерации | T-5 | pytest unit | draft |
| G-2 | FR-2 | spec.md §8 | AC-6: валидация бизнес-правил при make scaffold | валидатор правил | T-6 | make check-gate | draft |
| G-2 | FR-3 | use-cases.md UC-1..UC-5 | AC-7: каждый use case проходит end-to-end | e2e-тест | T-7 | make e2e | draft |
| G-2 | FR-4 | spec.md §14 | AC-8: UX-ответ под адресатом с сохранением тона логирования | UI-тест + ревью тона | T-17 | make check-full | draft |
| G-2 | FR-5 | spec.md §15 | AC-9: fallback на локальный Ollama при режиме auto | make secrets-scan | T-18 | make secrets-scan | draft |
| G-3 | UC-1 | spec.md §11 | AC-9: специалист подбирается по 3 критериям (навык, тон, скилл-уровень) | UI-тест релевантности | T-9 | make test-unit | draft |
| G-3 | UC-2 | spec.md §13 | AC-10: тон ответа под адресатом (P-1..P-4) | prompt-filter тест | T-10 | make lint-py | draft |
| G-3 | UC-3 | spec.md §9 | AC-11: рефакторинг pipeline сканирует → классифицирует → кластеризует → генерирует шаблоны | BPMN end-to-end | T-11 | make render | draft |
| G-3 | UC-4 | spec.md §15 | AC-12: UX-первая страница загружается за < 2s, показывает trust-маркеры | визуальный тест + LCP | T-12 | make check-full | draft |
| G-4 | Q-1 | open-questions.md | AC-13: {Q-1} закрыт: онтология Skills задокументирована | чек-лист Q-1 | T-13 | make check-dor | draft |
| G-4 | Q-2 | open-questions.md | AC-14: {Q-2} закрыт: Tone-of-Voice правило принято | чек-лист Q-2 | T-14 | make lint-py | draft |
| G-4 | Q-3 | open-questions.md | AC-15: {Q-3} закрыт: архитектура рефакторинга описана | чек-лист Q-3 | T-15 | make render | draft |
| G-4 | Q-4 | open-questions.md | AC-16: {Q-4} закрыт: UX-триггеры доверия реализованы | чек-лист Q-4 | T-16 | make secrets-scan | draft |

## Проверка полноты

- [ ] у каждого требования есть бизнес-цель (G-1..G-4)
- [ ] у каждого требования есть критерий приёмки (AC-1..AC-16)
- [ ] у каждого требования есть адресат (компонент или тест)
- [ ] у каждого требования есть задача (T-1..T-16) и статус покрытия
- [ ] статус verified или superseded требует заполненного Коммит / тест
gt: Все 17 требований покрыты от G-1 через G-5
