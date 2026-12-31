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

## Что сделано (2026-12-31)

- [x] `scripts/idea_to_spec/source_manifest.py` — логика на stdlib:
      `record_file` (копирует файл в `sources/raw/<id><ext>`), `record_url`
      (проверка `robots.txt` через `urllib.robotparser`, затем скачивание в
      `sources/raw/<id>.md`), `resolve_source_id`/`next_source_id` (следующий
      свободный `S-NNN`), `effective_status` (внешний источник не выше
      «требует проверки»), `sha256_bytes`, `append_entry` (append-only). Сеть
      подменяется (`robot_parser`, `fetch`) — тесты без сети.
- [x] `scripts/record_source.py` — CLI: `--file`/`--url` взаимоисключающие,
      `--source-id`, `--kind`, `--license`, `--status`, `--note`, `--added-by`,
      `--retrieved`.
- [x] Makefile: `make record-source RUN=... FILE=...|URL=...` (в `.PHONY`).
- [x] `tests/test_record_source.py` — 11 тестов: поля и копия файла, повторный
      файл → новая строка (append-only), отсутствующий файл, занятый
      `source_id`, существующий `raw/<id>`, robots.txt-запрет (ничего не
      сохранено), разрешённый url + понижение статуса, CLI (0/1),
      взаимоисключение `--file`/`--url`.

**Проверки:** `make lint-py` — ruff + mypy strict чисто; `pytest -m 'not slow
and not taskhub'` — 972 passed (было 961, +11); `check-sync` — своих находок
нет (остаются предсуществующие `quality_gates.*`); `check-public`,
`check-refs` — OK.

