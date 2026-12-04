# Спецификация — sdd-001
>
> Режим прогона: `hybrid` (вопросы только на развилках: контур, пользователи, платежи, интеграции LLM).
> Все неподтверждённые факты — [допущение] / [гипотеза] с явной пометкой.
>
## 2. Use cases

| ID | Актор | Цель | Шаги |
|---|---|---|---|
| UC-1 | Технический писатель (P-1) | Создать иерархию категорий Skill/Tag | 1. Собрать требования (BR-1, Q-1)<br>2. Определить структуру (плоскую/вложенную)<br>3. Задать категории: Technical Writing, AI Agent Orchestration, LLM Pipeline Automation, RAG Architecture<br>4. Записать в spec.md §6 и domain-map.mmd |
| UC-2 | AI-оркестратор (P-2) | Определить системный промпт | 1. Правила переформатирования под адресатом<br>2. Tone of Voice фиксация<br>3. Записать в spec.md §13 и prompt-flow.mmd |
| UC-3 | Автоматизатор (P-3) | Задокументировать архитектуру агентов | 1. Сканирование базы знаний<br>2. Классификация<br>3. Кластеризация<br>4. Шаблоны реструктуризации<br>5. Черновики организации хранилища<br>6. Записать в spec.md §9, agent-workflow.mmd, BPMN |
| UC-4 | RAG-архитектор (P-4) | Описать UX-триггеры доверия | 1. Визуальные маркеры<br>2. Неявная рекомендация<br>3. Релевантность профиля намерению<br>4. Записать в spec.md §15 (dmn.mmd), cjm.md |
| UC-5 | Архитектор (P-1) | Связать требования через трассировку | Собрать матрицу: BR-1→UC-1, BR-2→UC-2, BR-3→UC-3, BR-4→UC-4 |

## 3. Функциональные требования

| ID | Требование | Источник |
|---|---|---|
| FR-1 | Онтология: категории Technical Writing, AI Agent Orchestration, LLM Pipeline Automation, RAG Architecture | BR-1, Q-1 |
| FR-2 | Системный промпт: обязательное переформатирование под адресатом | BR-2, Q-2 |
| FR-3 | Архитектура рефакторинга: сканирование→классификация→кластеризация→шаблоны→черновики | BR-3, Q-3 |
| FR-4 | UX-триггеры: визуальные маркеры, неявная рекомендация, релевантность | BR-4, Q-4 |
| FR-5 | Трассировка: все FR-ID ссылаются на BR-ID | FR-5 |

## 4. Нефункциональные требования

| ID | Категория | Требование |
|---|---|---|
| NFR-1 | Технологический стек | Python 3.11+, Node 18+, mmdc >= 12.0.0, Ollama qwen3:8b, Markdown-промпты |
| NFR-2 | Безопасность и приватность | Локальный запуск, данные не уходят во внешние службы по умолчанию; 152-ФЗ / GDPR |
| NFR-3 | Производительность | Полный цикл не более 1 рабочего дня, генерация диаграмм не более 30 сек |
| NFR-4 | Поддерживаемость | Все ID уникальны и трассированы, make check-run RUN=sdd-001 проходит |
| NFR-5 | Режим прогона | auto / chat / hybrid — записывается в brief.md |

## 5. Интеграции

| Откуда | Куда | Контракт |
|---|---|---|
| — | — | Отсутствуют (локальный запуск) |

## 6. Данные и безопасность

### Классификация данных

- **Публичные**: онтологии навыков, диаграммы, use cases (публикуются в проектах).
- **Конфиденциальные**: нет (локальный запуск).
- **ПДн (152-ФЗ / GDPR)**: нет в этом фреймворке, но артефакты могут ссылаться на данные проекта.

### Data residency (локализация)

- Артефакты хранятся в репозитории проекта.
- Для контура РФ: 152-ФЗ (при наличии ПДн в входных данных).
- Для команды в ЕС: GDPR (оценочный уровень, оценка не проводилась).

### Срок хранения и удаление

- Политика retention: artifacts удаляются при `make clean` или manual removal.
- Нет автоматического удаления по таймеру.

### Шифрование

- При хранении: файлы проекта управляются системой репозитория (git).
- При передаче: git over SSH или HTTPS (на усмотрение проекта).

#### Сущности (Entity Relationship)

> Источник для ER-диаграммы (`diagrams/er.mmd`). Перечислить таблицы / сущности и отметить, где есть ПДн.

| Сущность | Атрибуты | ПДн | Зависимости |
|---|---|---|---|
| Specialist (специалист) | id, name, skills [Технический писатель, AI Agent Orchestration, LLM Pipeline Automation, RAG Architecture], persona_id | [да/нет — зависит от проекта] | BR-1, Q-1, personas.md |
| Skill (навык) | id, name, category (Technical Writing \| AI Agent Orchestration \| LLM Pipeline Automation \| RAG Architecture) | нет | FR-1, UC-1 |
| Tag (тег) | id, name, category | нет | FR-1, UC-1 |
| Profile (профиль) | id, specialist_id, trust_markers, relevance_score, voice_formatting | зависит от проекта | FR-4, UC-4, cjm.md |

## 7. Открытые вопросы

См. `open-questions.md` для полного реестра (Q-1 … Q-4).
Основные темы:
- Q-1: иерархия категорий Skill/Tag (плоская/вложенная).
- Q-2: готовый Tone of Voice документ или c0.
- Q-3: интеграция существующих RAG-корпусов.
- Q-4: данные о поведении пользователей (CJM, аналитика).

## 8. Ссылки на артефакты

- `brief.md` — бриф и контур.
- `open-questions.md` — реестр открытых вопросов.
- `business-requirements.md` — бизнес-требования (BR-1 … BR-4).
- `spec.md` — этальная спецификация (разделы 1–8).
- `use-cases.md` — use cases (UC-1 … UC-5).
- `functional-requirements.md` — функциональные требования (FR-1 … FR-5).
- `nonfunctional-requirements.md` — нефункциональные требования (NFR-1 … NFR-5).
- `personas.md` — персоны (P-1 … P-4).
- `jtbd.md` — задачи, которые нанимает продукт.
- `agent-workflow.mmd` — BPMN схема (scan→classify→cluster→templates→draft).
- `prompt-flow.mmd` — диаграмма системного промпта.
- `cjm.md` — карта Journey.
- `dmn.mmd` — правила бизнеса (Tone of Voice + prompt suppression).
- `risk-register.md` — риски.
- `human-oversight-plan.md` — план человека-надзора.
- `validation-report.md` — отчет о валидации.
- `hallucination-log.md` — журнал галлюцинаций.
- `traceability-matrix.md` — матрица трассировки требований.
- `run-report.md` — отчет о прогоне.

## 9. Архитектура и процессы

### Слои / компоненты (C4)

- **Presentation**: Vite dev server, Markdown-рендерер, mmdc диаграммы.
- **Application**: Python-скрипты scaffold/render/check, idea-to-spec-framework orchestrator.
- **Domain**: Онтология (Skill/Tag), Tone-of-Voice правила, Agentic knowledge pipeline (scan→classify→cluster→templates→draft), UX-ranking rules.
- **Infrastructure**: GNU Make, uv, Ollama qwen3:8b, Markdown-файлы, Mermaid диаграммы.

### DFD уровень 1

3. **Вывод** (Output): запись артефактов в output/sdd-001/.
4. **Валидация** (Check): make check-run RUN=sdd-001.

### Хранилища (DFD / ER)

- D1: output/sdd-001/ — все артефакты прогона.
- D2: diagrams/ — Mermaid диаграммы (er.mmd, domain-map.mmd, agent-workflow.mmd, prompt-flow.mmd, dmn.mmd, state.mmd, cjm.mmd, service-blueprint.mmd).

### Disaster Recovery (RTO / RPO)

- Для критичных компонентов (шаблоны диаграмм, онтологии): RTO — ручной перезапуск scaffold, RPO — последнее состояние в git.
- Неопределённый RTO/RPO — это допущение (см. ADR-1), а не "не важно".

| Компонент | RTO | RPO | Мера |
|---|---|---|---|
| output/sdd-001/ артефакты | ручной перезапуск scaffold | последний commit | make scaffold RUN=sdd-001 |
| diagrams/ Mermaid-матрица | перегенерация mmdc | последний successful run | mmdc + git restore |

## 10. ADR

| ID | Решение | Контекст | Статус | Рассмотренные альтернативы (Pros/Cons) | Последствия |
|---|---|---|---|---|---|
| ADR-1 | Локальный запуск без внешней LLM (только Ollama qwen3:8b) | Цели: приватность, отсутствие стоимости API, простота развертывания | Proposed | Рассмотренные альтернативы (pros/cons): 1) Облачная LLM (OpenAI, Anthropic) — +: качество, скорость; —: стоимость, PII, задержки сети, требования к инфраструктуре. 2) Гибридный подход (Ollama + облачная LLM для сложных задач) — +: гибкость, сохранение приватности для базовых задач; —: сложность синхронизации, дополнительная инфраструктура | Последствия | Локальная генерация всех артефактов на Ollama qwen3:8b гарантирует отсутствие PII и стоимости API, но может уступать качеству облачных моделей для сложных задач; fallback на внешнюю LLM возможен только при waiver в TaskHub.

## 17. Service blueprint

> Заполняется: у сервиса есть frontstage, backstage и поддерживающие процессы; связывается с `cjm.md`.

- **Frontstage**: действия пользователя по шагам CJM (JTBD-1 … JTBD-4).
- **Backstage**: что делает система в ответ (генерация артефактов через roles, диаграммы, валидация).
- **Support**: Make, Python, mmdc, Ollama qwen3:8b, идея-to-spec-framework скрипты.

Питает: `diagrams/service-blueprint.mmd`. Связывает с `cjm.md`.

> +: автономность, меньше вопросов за гейт
> -: риск утечки PII, передача через границы LLM, невозможность аудита
2. Режим chat (≤ 3 вопросов за гейт)
> +: баланс автономности и контроля
> -: искусственное ограничение, может блокировать прогресс
**Последствие**: Режим записывается в brief.md; auto-флагирован как high-risk.

## 11. Домены и события (DDD)

> Неприменимо (DDD-метод не требуется для этого фреймворка).

с domain-driven design — проектирование с учетом доменов (bounded contexts), а не единого монолитного model. ADR-1 в ADR-registry.
## 12. Происхождение данных

> Неприменимо (нет внешних источников, PII или трансформаций данных).

> Причина: все артефакты генерируются из 4 входных ontologies в локальном процессе.

## 13. AI / RAG

> Заполняется: есть LLM (Ollama qwen3:8b), RAG-архитектура, агентный цикл, eval.

### Ingestion

- Источники: 4 ontologies (Skill taxonomy, Tone-of-Prompt architecture, Agentic knowledge refactoring pipeline, UX-first-page trust).
- Чанкинг: категоризация навыков, разделение промпт-архитектуры на блоки, разделение этапов агента, разделение UX-триггеров.
- Обновление индекса: запись в онтологию (spec.md §6), системный промпт (spec.md §13), схему агента (spec.md §9), правила UX (spec.md §15).

### Retrieval

- Поиск: трассировка требований к BR-ID/FR-ID/UC-ID/NFR-ID.
- Rerank: сортировка по relevance (BR match, Q-closure, Spec-gate status).
- Фильтры: Q-открыт/закрыт, BR-принято/допущение, Spec-gate пройден/не пройден.
- Цитаты: ссылки на BR, FR, UC, Q в spec.md и диаграммах.

### Схема векторного хранилища

- Сущности: Skill (id, name, category), Tag (id, name, category), Specialist (id, name, skills), Profile (id, specialist_id, trust_markers, relevance_score, voice_formatting).
- Метаданные: source_ontology, category, hierarchy_level, is_abstract.
- Размерность: зависит от embeddings модели (если используется), иначе — категориальные метки.

### Цикл агента

- Состояния: scan → classify → cluster → templates → draft → validation → Spec-gate.
- Инструменты: Make, Python, mmdc, promptfoo, idea-to-spec-framework scripts.
- Критерии остановки: FR-5 (все трассировано), NFR-4 (make check-run проходит), Spec-gate пройден.

### Обратная связь

- Лог → eval → правка промптов/индекса.
- Hallucination-log.md обновляется при каждом этапе.
- Prompt-flow.mmd корректируется на основе eval-результатов.

### Model selection и eval metrics

- Модель: Ollama qwen3:8b (локально, NFR-1).
- Метрики: Spec-gate пройден (make check-run), трассировка BR→FR→UC→Q, ≥80% требований приняты без переписывания.

## 14. Инфраструктура и сеть

> Неприменимо (нет развёртывания, зон доверия или IaC).
> Для файлового фреймворка — "не применимо".

- **Зоны и подсети**: что где живёт, что наружу.
- **Модули IaC**: root module, сети, БД, окружения.

Питает: `diagrams/network-topology.mmd`, `diagrams/iac.mmd`.

## 15. Бизнес-правила и решения

> Заполняется: правила ветвятся и требуют таблицы решений (Tone of Voice + prompt suppression).

| ID | Условия | Решение | Источник правила |
|---|---|---|---|
| BR-1 | Категории навыков: строго определенные (Technical Writing, AI Agent Orchestration, LLM Pipeline Automation, RAG Architecture) | Онтология Skills/Tag задокументирована (spec.md §6) | Q-1, UC-1 |
| BR-2 | Tone of Voice и системный промпт: обязательное переформатирование ответа под адресатом | Системный промпт и правила подавления "сырого" вывода LLM (spec.md §13, prompt-flow.mmd) | Q-2, UC-2 |
| BR-3 | Архитектура рефакторинга: сканирование→классификация→кластеризация→шаблоны→черновики | Схема агента/субагента (spec.md §9, agent-workflow.mmd, BPMN) | Q-3, UC-3 |
| BR-4 | UX-триггеры доверия: визуальные маркеры, неявная рекомендация, релевантность | Требования UX-первой страницы (spec.md §15, dmn.mmd, cjm.md) | Q-4, UC-4 |

## 16. Границы процесса (SIPOC)

> Неприменимо (нет зафиксированных поставщиков, входов, выходов и потребителей в смысле SIPOC для этого фреймворка).

## 17. Service blueprint

> Заполняется: у сервиса есть frontstage, backstage и поддерживающие процессы; связывается с `cjm.md`.

- **Frontstage**: действия пользователя по шагам CJM (JTBD-1 … JTBD-4).
- **Support**: Make, Python, mmdc, Ollama qwen3:8b, идея-to-spec-framework скрипты.

Питает: `diagrams/service-blueprint.mmd`. Связывает с `cjm.md`.

## 18. Жизненные циклы сущностей

> Заполняется: у сущности есть статусы и правила переходов. Переход без правила — дыра в требованиях.

| Сущность | Состояния | Переходы | Условия перехода |
|---|---|---|---|
| Specialist (специалист) | [live, archived] | create → archive | create: git add + make scaffold; archive: make clean или manual removal |
| Skill (навык) | [active, deprecated] | add → deactivate | add: Q-1 закрыт, BR-1 принято; deactivate: замена на новый навык в онтологии |
| Tag (тег) | [active, deprecated] | add → deactivate | аналогично Skill |
| Profile (профиль) | [generated, archived] | generate → archive | generate: make scaffold RUN=sdd-001; archive: make clean |

Диаграмма state.mmd показывает переходы между состояниями сущностей.
