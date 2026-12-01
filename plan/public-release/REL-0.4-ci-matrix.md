---
id: REL-0.4
title: "REL-0.4. CI-матрица: 3.11, 3.12, 3.13"
type: subtask
status: ready
priority: P2
effort: 2
unit: hours
depends_on: [REL-0.1]
parent: REL
tags: [ci, release, platforms]
rice: {R: 4, I: 3, C: 0.85, score: 5.1}
meta:
  plan: plan/public-release/README.md
  epic: REL
acceptance_criteria:
  - "`ci.yml`: matrix python-version [3.11, 3.12, 3.13] на ubuntu-latest"
  - "все три job'а зелёные на `make check`, `make lint-py` и pytest"
  - "`requires-python >=3.11,<3.14` соответствует проверяемому диапазону"
---

## Зачем

`requires-python = ">=3.11,<3.14"` заявляет три версии, а гоняется одна:
`ci.yml` — один job `ubuntu-latest`, локальный venv 3.12.3, и комментарий в
`pyproject.toml` честно признаётся, что 3.12 — единственная версия CI.

Публичный пакет с заявленным диапазоном и непроверенной половиной — это
обещание без измерения. Для 3.13 риск не гипотетический: `pytest 9`,
`ruff` и `mypy` в dev-группе меняют поведение, а `pyyaml` после REL-0.1
попадает в `dependencies` и должен ставиться на всех трёх версиях.

## Что делаем

1. Матрица `python-version: ['3.11', '3.12', '3.13']`.
2. `uv sync --all-groups` на каждой версии; кэш uv ключуется версией.
3. Найденные несовместимости чиню в рамках этой карточки, а не «отдельной
   задачей потом»: иначе матрица останется красной и её отключат.
4. macOS-job из комментария `ci.yml` — отдельная строка матрицы `os`,
   только после зелёных трёх версий на ubuntu.

## Границы

- Windows native не заявляем (D034): Windows — WSL2, `docs/platforms.md`.
- PyPy не заявляем: тулчейн (make/node/mmdc) от интерпретатора не зависит,
  но поддержка без замера в CI — обещание без измерения.
