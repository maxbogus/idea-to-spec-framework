---
id: REL-0.5
title: "REL-0.5. Публикация 0.4.0: trusted publishing по OIDC"
type: subtask
status: ready
priority: P1
effort: 2
unit: hours
depends_on: [REL-0.1, REL-0.2, REL-0.3, REL-0.4]
parent: REL
tags: [release, pypi, ci]
rice: {R: 7, I: 5, C: 0.85, score: 14.9}
meta:
  plan: plan/public-release/README.md
  epic: REL
acceptance_criteria:
  - "версия 0.4.0 в pyproject.toml, `uv.lock` пересобран, тег `v0.4.0`"
  - "публикация через GitHub Actions OIDC (trusted publishing), токенов в секретах нет"
  - "`pip install idea-to-spec-framework==0.4.0` в чистом venv; `idea-to-spec-framework connect --framework .` работает"
  - "в чистом venv `make check` проходит (проверка REL-0.1 вживую, а не в теории)"
  - "README описывает состав колеса (включая `output/`) — D033"
---

## Зачем

Публиковать нужно не «когда всё готово», а как только пакет перестал врать о
себе: `REL-0.1` (зависимости) и `REL-0.2` (sdist). 0.4.0 — инфраструктурный
релиз: он проверяет пайплайн trusted publishing на дешёвом наборе изменений,
а не на релизе, где одновременно меняются покрытие полей и MCP.

Второй релиз (0.5.0) собирается после `TRUST` — тогда на странице PyPI
появляются цифры покрытия, а не обещания.

## Что делаем

1. Bump 0.4.0, `uv lock`, тег, запись в HANDOFF.
2. Workflow `publish.yml`: `id-token: write`, `uv build`, `uv publish`
   без токенов — trusted publishing настраивается на стороне PyPI.
3. Smoke в чистом venv: установка, `connect`, `export --dest`, проверка
   `make check` в развёрнутом каталоге.
4. README: состав колеса и «минимум зависимостей» (следствие D032/D033/D034 —
   чего в пакете нет и почему).

## Границы

- Отзыв версии с PyPI не планируем: 0.4.0 проверяется smoke-установкой до
  публикации, а не после.
- `test.pypi.org` используем только если первый прогон workflow упадёт по
  правам OIDC — и это фиксируется в ledger, а не в чате.
