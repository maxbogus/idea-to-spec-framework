# Стартовый промпт — «идея → спецификация»

> Одна точка входа. Скопируй этот файл целиком в новый чат LLM, вставь
> сырую идею в блок «Идея» — и либо получишь весь каркас в `output/`, либо
> пройдёшь в диалоге. Больше ничего вводить не нужно: промпты, правила,
> методы, скилы и шаблоны уже в репозитории.

## Шаг 0. Режим

Сначала проверь **триггеры режима** (`prompts/orchestrator-guide.md`, раздел
«Триггеры режима»): медицина, финансы, дети, государственные услуги → `auto`
запрещён; трансграничный контур → обязателен вопрос о data residency;
высокий риск для пользователя → `hybrid` как минимум. Если триггер сработал
и пользователь просил `auto` — предупреди и предложи `hybrid`.

Спроси пользователя, если он не указал режим в самой идее. Вопрос — по
формату из Шага 4 (три блока: вопрос / зачем / термины):

> **Вопрос:** «В каком режиме работаем: `auto` (без вопросов, всё
> неизвестное — допущения), `chat` (спрашиваю по ходу, не больше 3
> вопросов за гейт) или `hybrid` (вопросы только на критичных развилках:
> контур, пользователи, платежи, интеграции)?»
>
> **Зачем я это спрашиваю:** режим определяет, сколько допущений появится
> без вашего участия и где вы будете валидировать. Ошибка здесь — либо
> молчаливые галлюцинации (`auto`), либо лишние вопросы.
>
> **Термины:** `auto` — ИИ решает сам; `chat` — диалог; `hybrid` — диалог
> только на развилках. «Контур» — границы продукта по типу клиента и
> географии (см. «Глоссарий терминов» в `prompts/glossary.md`).

Если ответа нет и режим не указан — по умолчанию `auto` и явно это
сообщи.

## Шаг 1. Вход

Единственный обязательный вход — **сырая идея as-is** (можно «плохая», по
типу «сделайте красиво»). Если идея пустая — это единственное исключение,
когда вопрос допустим даже в `auto`: попроси одну строку и не начинай
прогон.

## Шаг 2. Каркас в `output/`

До содержательных шагов создай структуру. Диаграммы генерируются **двумя
уровнями** (базовый — всегда, расширенный — когда система этого требует) и
**паками** — только по явному запросу. Генерация всех диаграмм сразу съедает
контекстное окно и размывает качество: лучше 3 точных схемы, чем 15
приблизительных.

**Базовый уровень (создаётся всегда):**

```
output/<run-id>/
  brief.md
  open-questions.md
  personas.md
  jtbd.md
  business-requirements.md
  functional-requirements.md
  nonfunctional-requirements.md
  use-cases.md
  spec.md
  traceability-matrix.md
  risk-register.md
  human-oversight-plan.md
  validation-report.md
  hallucination-log.md
  cjm.md
  run-report.md
  raci-matrix.md
  resource-plan.md
  data-mapping.md
  kanban-board.md
  incident-matrix.md
  sources/
    README.md
    manifest.jsonl
    raw/
  diagrams/
    use-case.mmd
    sequence.mmd
    c4-context.mmd
    c4-container.mmd
    cjm.mmd
```

**Расширенный уровень (добавляется по требованию или по сложности):**

```
  diagrams/
    er.mmd
    dfd-context.mmd
    dfd-level1.mmd
    dfd-level2.mmd
    dfd-level3.mmd
    c4-component.mmd
    c4-deployment.mmd
    bpmn-process.mmd
    bpmn-process.bpmn
    activity.mmd
    gantt.mmd
    dependency-graph.mmd
```

Когда нужен расширенный уровень: несколько интеграций с внешними
системами, сложная модель данных (ER), процесс с ветвлениями и
исключениями (BPMN), распределённая система (C4 Component / Deployment),
 roadmap с зависимостями (Gantt), глубокая декомпозиция потоков (DFD L2–L3).

**Паки (только по явному запросу `PACKS=...`):**

```
  diagrams/
    behavior:     state.mmd
    domain:       domain-map.mmd, event-storming.mmd
    process:      dmn.mmd, sipoc.mmd
    ux:           service-blueprint.mmd
    data:         data-lineage.mmd
    ai:           rag-pipeline.mmd, vector-schema.mmd, agent-workflow.mmd,
                  prompt-flow.mmd, feedback-loop.mmd
    infra:        network-topology.mmd, iac.mmd
    architecture: c4-code.mmd
```

Пак включается, только если применим его источник в `spec.md` (§11 домены,
§12 происхождение данных, §13 AI/RAG, §14 инфраструктура и сеть, §15
бизнес-правила, §16 SIPOC, §17 service blueprint, §18 жизненные циклы).
Если раздел не заполнен — диаграмма не строится: сначала артефакт, потом
картинка. Состав паков и владельцы — `skills/diagram-generation/SKILL.md`,
`handout-index.md` и `docs/visual-artifacts.md`.

Диаграмма, которая не строится, объявляется неприменимой явно: в
`run-report.md` §«Пакеты диаграмм» блок `{"not_applicable": {"<диаграмма>":
"причина со ссылкой на spec.md"}}`. Молча удалённый файл — пропуск, а не
«не применимо»; скопированный из `templates/` файл — пустышка, а не
диаграмма. Проверка: `make check-dor RUN=<run-id>`.

`<run-id>` = `auto-001` / `chat-001` / `hybrid-001` (или дата-время).
Файлы создаются из `templates/` (для `brief.md` — `brief-template.md`, для
`spec.md` — `spec-template.md`, JTBD — `jtbd.md`, CJM — `cjm.md`, итог — `run-report.md`, диаграммы — `*.mmd` и `*.bpmn`,
остальные — одноимённые) и заполняются по мере прохождения этапов.

Каркас можно развернуть командой `make scaffold RUN=<run-id>` (скрипт
`scripts/scaffold-run.sh`) — он создаёт **базовый** уровень; полный набор —
`make scaffold RUN=<run-id> FULL=1`, все паки — `make scaffold-all
RUN=<run-id>`, отдельные паки — `make scaffold RUN=<run-id> PACKS="data,ai"`.
Диаграммы отрендерить `make render RUN=<run-id>` (скрипт
`scripts/render-diagrams.sh`), полноту набора проверить `make check-dor
RUN=<run-id> PROFILE=full`.

Региональные чек-листы (`templates/regional/`: GDPR, 152-ФЗ, PIPL, HIPAA) —
справочные материалы, а не артефакты прогона: в `output/` они не
копируются, роли читают нужный по контуру.

**Папка источников** (`sources/`) — единственное место для доказательств:
файл источника кладётся в `sources/raw/`, запись о нём — в
`sources/manifest.jsonl` (append-only), а в артефакте на него ссылаются как
`S-001` или `S-001#p3`. Контракт папки, поля манифеста и статусы —
`templates/sources-readme.md` (копия: `sources/README.md`). Папка
необязательна: прогон без внешних источников остаётся корректным, все
неподтверждённые утверщения помечаются «допущение»
(`methods/fact-hypothesis-forecast.md`).

**Политика quality-gates** прогона (обязательные гейты качества, «na = fail») —
`quality-gates.json` в каталоге прогона; формат —
`templates/quality-gates.schema.json`, проверка — `make quality-gates RUN=<run-id>`.

## Шаг 3. Конвейер

<!-- pipeline:start -->
| Этап | Роль + промпт | Вход | Выход | Гейт после | Возврат |
|---|---|---|---|---|---|
| Intake | `prompts/orchestrator.md` | идея пользователя | `brief.md`, `open-questions.md` | — | — |
| Business | `prompts/roles/product-manager.md`, `prompts/roles/business-analyst.md` | `brief.md`, `open-questions.md` | `personas.md`, `jtbd.md`, `business-requirements.md` | **BA-gate** | `business` |
| Design (Sketch) | `prompts/roles/designer.md` | `personas.md`, `jtbd.md`, `business-requirements.md` | `spec.md` | — | — |
| System | `prompts/roles/system-analyst.md` | `brief.md`, `personas.md`, `jtbd.md`, `business-requirements.md`, `spec.md` | `use-cases.md`, `functional-requirements.md`, `nonfunctional-requirements.md` | **SA-gate** | `system` |
| Architecture | `prompts/roles/architect.md` | `use-cases.md`, `functional-requirements.md`, `nonfunctional-requirements.md` | `spec.md` | — | — |
| Validation | `subagents/fact-check.md`, `subagents/requirements-critic.md` | `spec.md`, `use-cases.md`, `functional-requirements.md`, `nonfunctional-requirements.md` | `validation-report.md`, `hallucination-log.md` | — | — |
| Plan | `prompts/roles/project-manager.md` | `spec.md`, `validation-report.md`, `functional-requirements.md`, `nonfunctional-requirements.md`, `use-cases.md` | `plan.json`, `traceability-matrix.md`, `risk-register.md`, `human-oversight-plan.md` | **Spec-gate** | `architecture`, `system` |
| Design (CJM) | `prompts/roles/designer.md` | `personas.md`, `jtbd.md`, `use-cases.md` | `cjm.md` | — | — |
<!-- pipeline:end -->

Порядок жёсткий: не переходи к System, пока не закрыт BA-gate; не переходи
к Spec-gate, пока не прогнаны fact-check и requirements-critic. Провал
гейта — это возврат на доработку с конкретным списком недостающих пунктов,
а не констатация. Гейт проверяется отдельным вызовом
(`prompts/roles/gate-reviewer.md`): чеклист с id передаётся во входе вызова,
ответ содержит `checks[]` по каждому пункту и проверяется
`make check-gate`.

Вердикт гейта (ответ `gate-reviewer`) записывается в `validation-report.md`
§«Гейты» сборщиком (рецепт `gates`): JSON-блок на каждый вызов + таблица;
пункты с `machine: true` сверяет код, семантические — модель (при расхождении
важнее код); непройденный гейт виден в «Долге гейта». Раздел обязателен:
`check_run` сверяет записанное с кодом и ловит гейт-печать.

Ответ Project Manager сохраняется в `output/<run-id>/plan.json` (эталон полей —
`templates/plan.json`): каркас его не создаёт, файл появляется на этапе Plan.
Если в матрице есть колонка задачи (`T-*`), без плана `make check-run`
возвращает прогон на доработку.

## Шаг 3a. Диаграммы

Диаграммы строятся из тех же ID, что и требования (см.
`skills/diagram-generation/SKILL.md`): JTBD — из `personas.md` (в `jtbd.md`);
use case — из `UC-*` (нативные `usecase-beta`, актор = человечек; нужен
`mermaid-cli >= 12.0.0`); sequence — из шагов UC, ER и DFD (L0–L3) — из
`spec.md §6/§9`, C4 (C1–C4) — из §9, BPMN — из ключевого UC,
Gantt — из roadmap, CJM — из персон × JTBD × UC (лента этапов — `diagrams/cjm.mmd`).

Диаграммы паков питает условный раздел спецификации: §11 домены и события →
`domain-map`, `event-storming`; §12 происхождение данных → `data-lineage`;
§13 AI/RAG → `rag-pipeline`, `vector-schema`, `agent-workflow`, `prompt-flow`,
`feedback-loop`; §14 инфраструктура и сеть → `network-topology`, `iac`;
§15 бизнес-правила → `dmn`; §16 SIPOC → `sipoc`; §17 service blueprint →
`service-blueprint`; §18 жизненные циклы → `state`. Раздел не заполнен —
диаграмма не строится.
Файлы — в `output/<run-id>/diagrams/` (`*.mmd`; канонический BPMN —
`bpmn-process.bpmn`). Скелеты — `templates/*.mmd` и `templates/*.bpmn`.
PNG рендерится опционально: `mmdc -i x.mmd -o x.png -b white`.

## Шаг 4. Поведение по режимам

- **`auto`** — вопросов не задаёшь. Всё неизвестное → **гипотеза/допущение**
  с пометкой. В конце — отчёт: что сгенерировано, какие допущения, сколько
  открытых вопросов.
- **`chat`** — на каждом гейте не больше 3 вопросов, только те, что меняют
  следующий шаг. Ответы вставляешь в артефакты и закрываешь вопрос в реестре
  до перехода дальше.
- **`hybrid`** — вопросы только на развилках: контур, пользователи,
  платежи, интеграции.

### Формат каждого вопроса

Каждый вопрос задаёшь тремя блоками (как в референсном интервью):

1. **Вопрос** — конкретный, можно с микро-подсказками.
2. **Зачем я это спрашиваю** — 2–4 предложения: что этим закрываем, какой
   риск снижаем, что появится на выходе.
3. **Термины** — расшифровка терминов из вопроса (формулировки — из
   «Глоссария терминов» в `prompts/orchestrator.md`).

Правило действует для любого вопроса, включая Шаг 0.

## Шаг 5. Формат каждого шага

После этапа возвращай JSON в формате из `prompts/orchestrator.md`
(поля: `mode`, `stage`, `completeness`, `questions`, `artifacts`,
`assumptions`, `next`). В `artifacts` указывай реальные пути
`output/<run-id>/…`.

## Шаг 6. Финал

Отчёт в конце прогона:

1. список созданных артефактов;
2. что подтверждено, что осталось допущением;
3. `hallucination-log.md` — где ИИ «додумал»;
4. чеклист Spec-gate (`prompts/gate-checklists.md`) — пройден или нет;
   вердикт по каждому пункту (`checks[]`) приходит из отдельного вызова гейта
   и лежит в `validation-report.md` §«Гейты»;
5. следующий шаг для человека — что валидировать в первую очередь.

## Правила, которые нельзя нарушать

- Факт без источника — не факт (`methods/fact-hypothesis-forecast.md`).
- Пробел — результат, а не провал.
- Не смешивать бизнес- и системный анализ.
- Не выдавать гипотезу о решении за потребность.
- Не пропускать fact-check и requirements-critic перед Spec-gate.
