---
id: REL-0.3
title: "REL-0.3. Метаданные пакета: страница PyPI без пустот"
type: subtask
status: ready
priority: P1
effort: 1
unit: hours
depends_on: []
parent: REL
tags: [packaging, release, metadata]
rice: {R: 6, I: 3, C: 0.95, score: 17.1}
meta:
  plan: plan/public-release/README.md
  epic: REL
acceptance_criteria:
  - "`readme = \"README.md\"` — страница PyPI не пустая"
  - "`[project.urls]`: Homepage, Repository, Issues"
  - "classifiers: Python 3.11–3.13, Documentation, Console, Beta (MIT-классификатор не ставится — PEP 639)"
  - "`license = \"MIT\"` (SPDX) + `license-files = [\"LICENSE\"]`"
  - "`uv build` не печатает предупреждений о метаданных"
---

## Зачем

Имя на PyPI свободно (проверено: 404 на `pypi.org/pypi/idea-to-spec-framework/json`),
но страница будет пустой: нет `readme`, нет `[project.urls]`, нет classifiers,
а лицензия объявлена таблицей `{ file = "LICENSE" }` вместо SPDX-строки.

Первый контакт с пакетом — страница PyPI, а не репозиторий. Час работы против
ощущения «пакет брошен» — самая дешёвая позиция в плане (score 17.1).

## Что делаем

1. `readme = "README.md"`; проверить, что README рендерится без картинок,
   которых нет в sdist.
2. `[project.urls]`: Homepage, Repository, Issues — на github.com/maxbogus.
3. classifiers: `Programming Language :: Python :: 3.11/3.12/3.13`,
   `Topic :: Software Development :: Documentation`, `Environment :: Console`.
   Классификатор лицензии **не** ставится: с `license = "MIT"` он конфликтует
   (PEP 639), и проверка метаданных считает это ошибкой.
4. `license = "MIT"` + `license-files = ["LICENSE"]` (PEP 639). Текущая форма
   `{ file = ... }` в новых бэкендах считается устаревшей.
5. `uv build` → предупреждений нет.

## Границы

- Описание (`description`) остаётся на русском: аудитория — русскоязычные
  команды, а английская строка без перевода README смысла не добавляет.
- Keywords не выдумываем списком из головы: берём термины, которые уже есть
  в README (спецификация, требования, JTBD, use cases, гейты).
