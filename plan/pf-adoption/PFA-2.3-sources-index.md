---
id: PFA-2.3
title: "PFA-2.3. sources/index.md из манифеста"
type: subtask
status: ready
priority: P3
effort: 2
unit: hours
depends_on: [PFA-0.2]
parent: PFA-2
tags: [sources, report, donor-LOC-PF-01]
rice: {R: 3, I: 1, C: 0.9, score: 1.35}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  epic: PFA-2
acceptance_criteria:
  - "make sources-index собирает sources/index.md из manifest.jsonl"
  - "таблица содержит id, название, дату, статус и где использован"
  - "повторная сборка идемпотентна: файл не меняется без изменений манифеста"
---

## Зачем

Манифест читает машина, а человеку нужна таблица: какие источники есть, что
подтверждено, а что «требует проверки». Донор собирает такой отчёт из журнала
(`review_markdown`); здесь — из манифеста.

## Что делаем

1. Генерация `sources/index.md` из `manifest.jsonl` (последняя запись по id).
2. Колонки: id, название, дата, статус, где использован (из ссылок `S-*`).
3. Цель `make sources-index RUN=...` и тест на идемпотентность.

## Границы

- Источник истины — манифест; `index.md` полностью генерируемый.
- Правки в `index.md` вручную не поддерживаются.

## Что сделано (2026-12-31)

- [x] Генерация `sources/index.md` из `manifest.jsonl` (последняя запись по id).
- [x] Колонки: id, название, дата, статус, где использован (из ссылок `S-*`).
- [x] Цель `make sources-index RUN=...` и тест на идемпотентность.
