---
id: PFA-0.1
title: "PFA-0.1. Контракт папки источников и каркас прогона"
type: subtask
status: review
priority: P1
effort: 2
unit: hours
depends_on: []
parent: PFA-0
tags: [sources, scaffold, donor-LOC-PF-01]
rice: {R: 5, I: 2, C: 0.9, score: 4.5}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  epic: PFA-0
acceptance_criteria:
  - "шаблон sources-readme.md в каталоге templates описывает структуру папки, поля манифеста, статусы и формат якоря S-001#p3"
  - "prompts/start.md перечисляет sources/ среди артефактов прогона и ссылается на шаблон"
  - "scripts/scaffold-run.sh создаёт sources/raw/ и пустой manifest.jsonl и не перезаписывает существующее"
  - "make scaffold RUN=src-smoke создаёт папку; make check-sync и make check-refs зелёные"
---

## Зачем

Папка источников — единственная точка входа для доказательств: и человек, и
агент кладут документы туда, а не «куда-то в проект». Без каркаса прогона её
никто не создаст, и проверка оснований будет искать файлы, которых нет.

## Что делаем

1. Шаблон `sources-readme.md` в каталоге `templates`: структура
   `sources/{manifest.jsonl,raw/,index.md}`, поля манифеста, статусы,
   формат якоря `S-001#p3`.
2. `prompts/start.md`: `sources/` в списке артефактов прогона и ссылка на
   шаблон — иначе `check-sync` не пропустит новый шаблон.
3. `scripts/scaffold-run.sh`: `mkdir -p sources/raw` и пустой
   `manifest.jsonl`; повторный запуск ничего не перезаписывает.
4. Тест на scaffold.

## Границы

- Проверок содержимого здесь нет — только каркас.
- Старые прогоны не трогаются: папка появляется при следующем `scaffold`.

## Что сделано (2026-11-30)

- [x] `templates/sources-readme.md` — контракт папки: структура
      (`sources/{README.md,manifest.jsonl,raw/}`), поля записи манифеста
      (`source_id`, `file`, `url`, `retrieved`, `kind`, `license`, `sha256`,
      `status`, `added_by`, опционально `note` и `title`), словарь статусов
      записи (`требует проверки` / `подтверждено` / `не прочитано`), якорь
      `S-001#p3` (абзац — группа строк через пустую, нумерация с 1).
      Правило: внешний источник не бывает `подтверждено`.
- [x] `prompts/start.md` — `sources/` в структуре Шага 2 + ссылка на контракт
      (иначе `check-sync` п.2 не пропустит шаблон).
- [x] `scripts/scaffold-run.sh` — `mkdir -p sources/raw`, пустой
      `manifest.jsonl`, копия контракта `sources/README.md`; существующие
      файлы не перезаписываются.
- [x] `handout-index.md` — владелец шаблона (`check-sync` п.7) и связка
      `collect-sources` → `sources/manifest.jsonl` + `sources/raw/`.
- [x] `architecture.md` — `sources/` в списке артефактов прогона.
- [x] `tests/test_scaffold_sources.py` — 6 тестов (создание папки, копия
      контракта, append-only манифеста и сохранность правок README при
      повторном scaffold, поля/статусы/якорь в контракте, ссылка из
      `start.md`).
- [x] Побочно: `tests/test_scaffold_matches_start.py` — `FILE_RE` расширен
      на `.jsonl` (манифест — часть каркаса).

**Проверки:** `make check` — exit 0; `make lint-py` — чисто; `pytest -m 'not
slow'` — 597 passed; `check-refs`, `check-fences`, `check-sync`,
`check-public` — OK.

**Находка:** свежий scaffold в `output/` ломает `make check-runs`
(`list_runs.py` считает прогон заполненным по строке `| Модель |` в
`run-report.md`). Smoke-развёртывание — во временном `OUT_ROOT`.

**Дальше:** `PFA-0.2` — `scripts/record_source.py`: контракт записи уже
зафиксирован в `templates/sources-readme.md`.
