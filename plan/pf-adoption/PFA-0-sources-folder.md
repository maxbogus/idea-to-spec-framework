---
id: PFA-0
title: "PFA-0. sources/ + manifest.jsonl: папка источников и машинная проверка оснований"
type: epic
status: backlog
priority: P1
effort: 13
unit: hours
depends_on: []
tags: [sources, evidence, gate, donor-LOC-PF-01]
rice: {R: 5, I: 2, C: 0.9, score: 0.7}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  scope: "P0: sources/raw + append-only manifest.jsonl, record_source.py, check_sources.py (схема, sha256, ссылки S-*, дословность), scaffold, BA-gate, skill, eval-кейс"
  children: "PFA-0.1 ... PFA-0.5"
acceptance_criteria:
  - "все дочерние задачи PFA-0.1 ... PFA-0.5 в статусе done или archived"
  - "make check зелёный на коде, реализующем папку источников"
---

## Зачем

`subagents/fact-check.md` требует дословную цитату, но проверяет её сама
модель. Донор `LOC-PF-01` держит источник в папке с манифестом и проверяет
дословность кодом (`knowledge_store.py`, `ground.py`, `materials.py`).

## Что делаем

1. Контракт папки: `output/<run>/sources/{manifest.jsonl,raw/,index.md}`;
   текст контракта — шаблон `sources-readme.md` в каталоге `templates`.
2. `scripts/record_source.py` — `--file` или `--url`; `source_id`, sha256,
   `retrieved`, `kind`, `license`, `status`, `added_by`; для URL —
   `urllib.robotparser`; запись в `manifest.jsonl` только дописывается.
3. `scripts/check_sources.py` — схема манифеста, уникальные `S-*`,
   существование файла, совпадение sha256, «внешний источник не бывает
   подтверждён», каждая ссылка `S-*` из артефактов есть в манифесте,
   цитата входит в файл дословно после нормализации (регистр, `ё`, кавычки,
   дефисные варианты, пробелы); отсутствие `sources/` — не ошибка.
4. Обвязка: `scripts/scaffold-run.sh` создаёт папку; `prompts/start.md`
   описывает её; `skills/collect-sources` получает шаги «сохранить в папку →
   записать в манифест → сослаться `S-001#p3`»; `skills/registry.yaml` —
   версия и `check`; `prompts/gate-checklists.yaml` — пункт BA-gate;
   `handout-index.md` — связка роль → скил → артефакт → гейт;
   1 eval-кейс в `eval/cases/roles.jsonl`.
5. `make check-sources`, включение в цель `check`.

## Границы

- Только stdlib: без `pymorphy3`, без TF-IDF.
- Старые прогоны в `output/` не ломаются: папки нет — проверка пропускается.
- Формат ссылки в требованиях: `S-001` или `допущение`.
