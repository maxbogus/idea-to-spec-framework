---
id: REL
title: "REL. Публикуемость: честные зависимости, sdist, метаданные, релиз 0.4.0"
type: epic
status: ready
priority: P1
effort: 9
unit: hours
depends_on: []
parent: ""
tags: [release, packaging, pypi]
rice: {R: 8, I: 5, C: 0.9, score: 4.0}
meta:
  plan: plan/public-release/README.md
  epic: REL
acceptance_criteria:
  - "все дочерние задачи REL-0.1 … REL-0.5 в статусе done или archived"
  - "`pip install idea-to-spec-framework` в чистом venv → `make check` проходит"
  - "sdist не содержит `plan/` и `.github/`, колесо — 8 МБ при лимите 100 МБ"
  - "0.4.0 опубликован через OIDC, без токенов в секретах"
---

## Зачем

Пакет собирается и почти готов к публикации: имя свободно (404 на PyPI),
hatchling, entry point, `force-include`, MIT. Но два измеренных дефекта делают
публикацию обманом: `make check` у потребителя падает на `import yaml`, а
sdist уносит каталоги, которые экспорт исключает.

Score эпика ниже суммы детей намеренно: та же формула `R*I*C/E`, где E — весь
поток. Сравнивать эпики между собой можно, сравнивать эпик с подзадачей — нет.

## Что делаем

Пять задач: зависимости (REL-0.1), паритет sdist (REL-0.2), метаданные
(REL-0.3), CI-матрица 3.11/3.12/3.13 (REL-0.4), публикация 0.4.0 (REL-0.5).
Обоснования и замеры — `plan/public-release/README.md`.

## Границы

Состав колеса не меняется (D033), CLI без make не делается (D034), адаптеры
трекеров сняты (D032), MCP остаётся в TaskHub (D031). 0.4.0 — инфраструктурный
релиз; цифры покрытия полей появляются в 0.5.0 после потока `TRUST`.
