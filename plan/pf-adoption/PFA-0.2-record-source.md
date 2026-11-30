---
id: PFA-0.2
title: "PFA-0.2. record_source.py: запись источника в append-only манифест"
type: subtask
status: ready
priority: P1
effort: 3
unit: hours
depends_on: [PFA-0.1]
parent: PFA-0
tags: [sources, provenance, donor-LOC-PF-01]
rice: {R: 6, I: 2, C: 0.9, score: 3.6}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  epic: PFA-0
acceptance_criteria:
  - "record_source.py пишет source_id (S-NNN), file, url, retrieved, kind, license, sha256, status, added_by"
  - "повторная запись того же файла дописывает строку, прошлые строки манифеста не меняются"
  - "для --url соблюдается robots.txt через urllib.robotparser; запрещённая страница не сохраняется"
  - "занятый source_id и существующий raw/<id> не перезаписываются — ошибка с понятным текстом"
  - "цель make record-source добавлена в Makefile; тесты и mypy strict зелёные"
---

## Зачем

Источник без происхождения — не основание: по нему нельзя понять, откуда
взята цифра, когда получена и не изменилась ли она. Донор (`knowledge_store.py`)
решает это манифестом с хешем, а `webfetch.py` — проверкой `robots.txt`.
Здесь то же правило, но на stdlib.

## Что делаем

1. `scripts/record_source.py` — аргументы `--file` и `--url` (взаимоисключающие),
   `--kind`, `--license`, `--status`, `--note`, `--added-by`.
2. `source_id` — следующий свободный `S-NNN`; `sha256` считается по байтам.
3. Запись дописывается в `sources/manifest.jsonl`; история не переписывается.
4. Для `--url`: `urllib.request` + `urllib.robotparser`; страница сохраняется
   в `raw/<id>.md` и только потом регистрируется.
5. Тесты: дубль файла, отсутствующий файл, повторный id, append-only,
   запрещённый robots.txt (без сети — подменённый парсер).

## Границы

- Внешний источник всегда получает статус не выше «требует проверки».
- Сеть по умолчанию не используется: сбор идёт по явной команде.
