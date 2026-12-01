---
id: DX
title: "DX. Машинный вход: `--json` и `schema_version` у гейтов"
type: epic
status: ready
priority: P1
effort: 4
unit: hours
depends_on: []
parent: ""
tags: [dx, json, mcp]
rice: {R: 8, I: 5, C: 0.9, score: 9.0}
meta:
  plan: plan/dx/README.md
  epic: DX
acceptance_criteria:
  - "дочерняя задача DX-0.1 в статусе done или archived"
  - "четыре гейта отдают JSON с `schema_version` при `--json`"
  - "человеческий stdout без флага не изменился"
---

## Зачем

Четыре MCP-тула из пяти разбирают человекочитаемый stdout. Правка формулировки
в гейте ломает тулу — и узнаётся об этом в другом репозитории.

## Что делаем

Одна задача: `--json` + `schema_version` у `check_run`, `check_gate`,
`check_dor`, `list_runs`, с обратной совместимостью текста.

## Границы

CLI-подкоманды без make сняты (D034): `--json` — флаг скриптов, а не новая
точка входа. `check-artifact-contract` получает JSON в `TRUST-0.1`, чтобы не
делать одну работу дважды.
