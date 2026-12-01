---
id: REL-0.1
title: "REL-0.1. Зависимости честно: pyyaml в dependencies, гейты через uv"
type: subtask
status: ready
priority: P1
effort: 2.5
unit: hours
depends_on: []
parent: REL
tags: [packaging, release, dependencies]
rice: {R: 8, I: 5, C: 0.9, score: 14.4}
meta:
  plan: plan/public-release/README.md
  epic: REL
  finding: F063
acceptance_criteria:
  - "`dependencies = [\"pyyaml>=6\"]` в pyproject.toml"
  - "`make check` зелёный в окружении, где установлены только `dependencies` (без dev-группы)"
  - "`PYTHON` ведёт через uv либо `check-prereqs.sh` перестаёт ломаться на значении с пробелом"
  - "новый тест: каждый сторонний импорт в `scripts/` объявлен в `dependencies` или dev-группе"
  - "README и AGENTS говорят «минимум зависимостей», а не «ноль зависимостей»"
---

## Зачем

`dependencies = []` — неправда для гейтов и для сборки прогона. `import yaml`
живёт в шести модулях, включая ядро: `idea_to_spec/artifact_writer.py`,
`role_schemas.py`, `gate_checklists.py`, `check_run.py`. Потребитель из PyPI
ставит пакет без dev-группы и получает `ImportError` на первой же проверке.

Вторая половина дефекта хуже первой: `PYTHON ?= python3` в **15** целях
Makefile обходит uv целиком. Даже объявленная зависимость не подхватится.
Локально всё зелено только потому, что в системном `python3` 3.12.3 случайно
стоят pyyaml 6.0.3 и pytest 9.0.3 — это не воспроизводимая среда (F063).

## Что делаем

1. `dependencies = ["pyyaml>=6"]`; в dev-группе pyyaml остаётся как якорь
   версии для тестов типов (`types-pyyaml`).
2. `PYTHON` направляется через uv. Внимание: `check-prereqs.sh` получает
   `PYTHON` как одну строку и вызывает `"$PYTHON" -c ...` — значение с
   пробелом (`uv run python`) сломает скрипт. Либо массив в Makefile, либо
   отдельная переменная для проверки prereq'ов.
3. Тест-сторож: скан импортов верхнего уровня в `scripts/` и `tests/` против
   `pyproject.toml`. Он ловит следующую необъявленную зависимость до
   публикации, а не после.
4. Формулировка: «минимум зависимостей: pyyaml» вместо «ноль зависимостей».

## Границы

- Контракты на JSON и `tomllib` **не** переводим: это 8+ часов и потеря
  комментариев в `artifact-contract.yaml`, где половина ценности — пояснения
  к `producer`, `dropped_fields` и рецептам.
- Extra `[gates]` не заводим: `make check` у потребителя всё равно должен
  работать без ручного выбора extras.
