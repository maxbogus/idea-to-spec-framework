---
id: MCP
title: "MCP. MCP-эндпоинт ITSF и интеграция с чатом: один трекер спецификаций"
type: epic
status: archived
priority: P2
effort: 13
unit: hours
depends_on: []
parent: ""
tags: [mcp, integration, chat]
rice: {R: 7, I: 5, C: 0.85, score: 6.0}
meta:
  plan: plan/mcp-integration/README.md
  epic: MCP
acceptance_criteria:
  - "все дочерние задачи M-0.1 ... M-0.7 в статусе done или archived"
  - "taskhub-mcp отдаёт ITSF-тулы: list_runs, check_run, build_run, export_taskhub, gate_verdict"
  - "eval-контракт ITSF-тулов зелёный без модели (как у существующих тулов)"
  - "Cline и personal-assistant видят ITSF-тулы"
---

> **Migrated to the taskhub project** (backlog tidy-up): the work is tracked in the TaskHub project `taskhub`; ITSF keeps only the `DX` `--json` contract checker (`tests/test_json_contract.py`).

## Зачем

Агент в чате не может говорить с ITSF: ITSF — библиотека и CLI, а не сервер.
Задачи ведутся в TaskHub, спецификации производятся в ITSF, и эти два мира
связаны только файловым контрактом `docs/backlog/itsf-<run>/`. Разговор
«дай мне задачу по проекту X» и «проверь мой прогон» в чате невозможен: нет
ни одного тула, который это делает.

Измерено: `taskhub-mcp` умеет 25+ тулов, но ни одного про ITSF;
`cline_mcp_settings.json` существует и пуст (`{}`) — Cline не подключён ни к
одному MCP-серверу; в `mcp-servers` 86 тулов, из них про ITSF — ноль.

## Что делаем

Семь задач: карточки, контракт тулов, реализация в `taskhub-mcp`,
eval-контракт, регистрация, подключение чат-клиентов, регистрация в общей
MCP-экосистеме.

Измерения, обоснования и границы — в карточках задач и в
`plan/mcp-integration/README.md`.

## Границы

Сервер живёт в TaskHub, а не в ITSF: ITSF — публичный MIT-пакет с
минимум зависимостей (`pyyaml`), и FastMCP туда не помещается. Направление зависимости —
одностороннее: TaskHub вызывает ITSF по его CLI, ITSF о TaskHub не знает.
