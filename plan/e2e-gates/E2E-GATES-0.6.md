---
id: E2E-GATES-0.6
title: "E2E-GATES-0.6. Писатель гейтов: раздел «Гейты» и долг гейта"
type: subtask
status: ready
priority: P1
effort: 3
unit: hours
depends_on: ['E2E-GATES-0.5']
parent: E2E-GATES
tags: [gates, artifacts]
rice: {R: 7, I: 4, C: 0.9, score: 6.3}
meta:
  plan: plan/e2e-gates/README.md
  epic: E2E-GATES
acceptance_criteria:
  - "write_run(run_dir, answers, gate_verdicts) пишет §«Гейты» в validation-report.md: JSON-блок и таблицу"
  - "та же таблица пишется в run-report.md из того же источника — две таблицы не могут разойтись"
  - "«Долг гейта» показывает: гейт не пройден, какие пункты провалены, куда возврат"
  - "check_run проверяет контракт вердикта; «гейт не пройден» — отдельный сигнал, а не тишина"
---

## Зачем

Вердикт должен попасть в файл, иначе его некому проверять. Раздел «Гейты» в `validation-report.md` уже есть в шаблоне, а `check_run` его уже умеет читать (`_check_gate_reports` → `validate_gate_payload`) — не хватает производителя.

Политика строгая (решение владельца): раздел «Гейты» обязателен, прогон без него — проблема.

## Что делаем

1. `write_run` получает третий параметр — список вердиктов в порядке вызовов (BA-gate ×2 — факт, а не шум).
2. Рецепт `gates`: JSON-блок ответа гейта (его прочитает `extract_gate_payloads`) + таблица.
3. Рецепт `gates_table`: та же таблица в `run-report.md`.
4. «Долг гейта»: что не закрыто, куда возврат.

## Границы

Остальные разделы `run-report.md` (метрики, журнал стадий) — задача L3-0.4: их пишет исполнитель прогона, а не сборщик.
