# План: MCP-эндпоинт ITSF и интеграция с чатом

> Статус: согласован 2026-12-01. Реализация перенесена в проект `taskhub`
> (backlog tidy-up): работа ведётся в TaskHub-проекте `taskhub`, а ITSF
> оставляет только `DX` — `--json` + `tests/test_json_contract.py`. Задачи
> `M-0.1` (карточки) и `M-0.2` (контракт) закрыты; `M-0.3`…`M-0.7` — в
> проекте `taskhub` (см. `docs/AGENT_API.md` там же).
>
> Каталог плана — `plan/` в корне фреймворка, не `docs/plan/`. План не должен
> попадать к потребителю: каталог `docs` тянется в колесо целиком, а
> `exclude` в `pyproject.toml` forced-записи не фильтрует (проверено на
> hatchling). Экспорт и колесо держат паритет — `plan` в `DEFAULT_EXCLUDE`.

## Зачем

Агент в чате (Cline, personal-assistant) не может говорить с ITSF: ITSF —
это библиотека и CLI, а не сервер. Задачи ведутся в TaskHub, спецификации
производятся в ITSF, и эти два мира связаны только файловым контрактом
`docs/backlog/itsf-<run>/`. Разговор «дай мне задачу по проекту X» и
«проверь мой прогон» в чате невозможен: нет ни одного тула, который это
делает.

Измерено: `taskhub-mcp` существует и умеет 25+ тулов, но ни одного про
ITSF; `cline_mcp_settings.json` существует и **пуст** (`{}`) — Cline не
подключён ни к одному MCP-серверу; в `mcp-servers` 11 серверов и 86 тулов,
из них про ITSF — ноль.

## Решение: где живёт сервер

**Сервер живёт в TaskHub** — `taskhub/src/taskhub/mcp/itsf_tools.py`, рядом
с существующим `tools.py`.

Обосновано семантической близостью, а не вкусом:

| Признак | ITSF | TaskHub |
|---|---|---|
| Уже держит «спеку» как сущность | артефакты в `output/<run>/` | `Document(type=spec/adr/design)`, версионирование, ресурс `project_specs` |
| Знает формат ITSF | — | `itsf:<run>:<id>`, `DEPENDENCY_SOURCE_IMPORT="itsf-import"`, `COLLECTION_MAP` |
| MCP-сервер | нет | **есть** (`taskhub-mcp`, `mcp>=1.0,<2`) |
| eval-контракт для MCP | нет | **есть** (`eval/cases/tool_contract.jsonl` + promptfoo, без модели) |
| Зависимости | **`pyyaml` — единственная runtime** (REL-0.1) | 14 |

TaskHub уже трекер спецификаций; ITSF их производит. Граница
«производство ↔ учёт» проходит по `docs/backlog/itsf-<run>/`. Один сервер
вместо двух, и ITSF остаётся без MCP-зависимостей.

**Направление зависимости — решающий довод.** TaskHub не должен импортировать
ITSF как библиотеку: ITSF-тулы работают с каталогом прогона **файлами** и
вызывают ITSF через `subprocess` по уже существующим командам Makefile
(`make check-run`, `make taskhub-export`). Тогда зависимости TaskHub → ITSF
нет вообще, а контракт тулов = контракт CLI.

Отвергнутые варианты:

- **В ITSF** — тянет MCP-стек (FastMCP → `mcp>=1.0`) в публичный пакет, где
  единственная зависимость — `pyyaml`, утяжеляет
  колесо публичного MIT-пакета, и TaskHub всё равно остаётся отдельным
  продуктом: два трекера вместо одного.
- **В `mcp-servers/`** — годится как клиентская точка входа, но registry и
  bridge живут в docker, а ITSF + TaskHub — локальные SQLite. Регистрация =
  третий слой для локального инструмента. Отложено до M-0.5.

## Поток

```
Cline / personal-assistant / любой MCP-клиент
        │ stdio
        ▼
   taskhub-mcp  (единая точка входа)
        ├── taskhub-тулы: create_task, change_status, add_note, get_next_item
        └── NEW itsf-тулы: list_runs, check_run, build_run, export_taskhub, gate_verdict
                                   │ subprocess → существующие команды Makefile
                                   ▼
                          idea-to-spec-framework (pip, dependencies = [])
```

## Контракт тулов (M-0.2)

Каждый тул — обёртка **одной существующей команды** Makefile. Новых команд в
ITSF не заводим: иначе у тула и у CLI появятся две правды.

| Тул | Вызывает | Ответ |
|---|---|---|
| `itsf_list_runs` | `make list-runs` | `{ok, out_root, run_count, runs[]}` |
| `itsf_check_run` | `make check-run RUN=<id>` | `{ok, run_id, problem_count, problems[]}` |
| `itsf_build_run` | `make scaffold RUN=<id>` | `{ok, run_id, path, created_count, skipped_count, created[]}` |
| `itsf_export_taskhub` | `make taskhub-export RUN=<id> DEST=…` | `{ok, run_id, dest, requirements, tasks, containers, problem_count, problems[], warnings[]}` |
| `itsf_gate_verdict` | `make check-gate FILE=…` | `{ok, gate, status, problem_count, missing[], return_to, problems[]}` |

Правила контракта:

- путь прогона — параметр, не константа;
- ошибка — структурированная (`ok: false`, `problems[]`), а не исключение
  наружу: агент читает результат, а не ловит traceback;
- счётчик всегда едет со своим списком: `run_count` рядом с `runs[]`,
  `problem_count` рядом с `problems[]`;
- формат разбора stdout — часть контракта: четыре команды из пяти печатают
  для человека, а не JSON (подробности — в карточке M-0.2);
- каждый тул документируется в `docs/AGENT_API.md` рядом с существующими.

Полная спецификация — в `docs/AGENT_API.md` репозитория TaskHub. Контракт
проверяется тестом: `uv run pytest tests/test_itsf_contract.py` (согласованность
документации, кейсов и реализации) и `make eval-mock-itsf` (исполнимость
набора). Реальные вызовы — `make eval-itsf`, они появятся после M-0.3.

## Порядок работ

```
M-0.1 → M-0.2 → M-0.3 → M-0.5 → M-0.4 → M-0.6 → M-0.7
```

M-0.7 (регистрация в `mcp-servers`) — последним: пока сервер не проверен
eval-контрактом, регистрировать его в registry нельзя.

Правило сессии: одна-две задачи за раз (см. `docs/HANDOFF.md`).

## Декомпозиция

Каждая задача — не больше 3 часов. Эпик — контейнер, в очередь не попадает;
исполняются только листья.

| ID | Задача | ч | Зависит |
|---|---|---:|---|
| M-0.1 | Карточки плана и импорт в TaskHub | 1 | — ✅ |
| M-0.2 | Контракт ITSF-тулов | 2 | M-0.1 ✅ |
| M-0.3 | Реализация ITSF-тулов в `taskhub-mcp` | 4 | M-0.2 |
| M-0.4 | Регистрация тулов и `mcp-config` | 1 | M-0.3 |
| M-0.5 | eval-контракт ITSF-тулов и pytest | 2 | M-0.3 |
| M-0.6 | Подключение к Cline и personal-assistant | 2 | M-0.4 |
| M-0.7 | Регистрация в `mcp-servers` (registry + bridge) | 1 | M-0.5 |

Итого: **13 ч**.

## Границы всего потока

- ITSF остаётся `dependencies = []`: MCP-зависимости не попадают в
  публичный MIT-пакет.
- Промпты ролей ITSF и eval-кейсы не меняются: контракт роли задаёт только
  промпт роли.
- TaskHub не получает зависимость от ITSF: только `subprocess` к его CLI.
- TaskHub и ITSF — **один продукт** с границей по формату `docs/backlog`;
  это не два трекера.

## Проверки

```bash
make check                        # полный гейт ITSF
make lint-py
uv run pytest tests -q -m 'not slow'
make e2e
```

В TaskHub:

```bash
uv run taskhub-mcp                # stdio-сервер
uv run taskhub mcp-config --stdout  # конфиг для клиента
make eval                         # MCP-контракт (реальные вызовы, без модели)
```

## Импорт плана в TaskHub (идемпотентно: `created 0, updated N`)

```bash
cd ~/Repositories/taskhub
uv run taskhub import-backlog --project idea-to-spec-framework \
  --path ~/Repositories/frameworks/idea-to-spec-framework/plan --dry-run
```
