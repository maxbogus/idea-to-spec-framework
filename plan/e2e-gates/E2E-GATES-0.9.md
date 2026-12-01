---
id: E2E-GATES-0.9
title: "E2E-GATES-0.9. Обвязка: документация, ledger, цели Makefile"
type: subtask
status: ready
priority: P2
effort: 1
unit: hours
depends_on: ['E2E-GATES-0.8']
parent: E2E-GATES
tags: [docs, ledger]
rice: {R: 5, I: 2, C: 0.9, score: 4.5}
meta:
  plan: plan/e2e-gates/README.md
  epic: E2E-GATES
acceptance_criteria:
  - "handout-index.md: кто пишет вердикт и где он живёт"
  - "prompts/start.md (Шаг 3): вердикт гейта → §«Гейты»"
  - "docs/HANDOFF.md: секция о гейт-вердиктах с измерениями"
  - "ledger: F045 (тихий рецепт), F046 (гейт не производился), F047 (ложные провалы), D028 (решения)"
  - "новые scripts/*.py прописаны в Makefile — требование check-sync п.3a"
---

## Зачем

Проверка, о которой никто не знает, не работает. Новый `gate_runner.py` без строки в Makefile молча ничего не проверяет, а гейт об этом не сообщает.

Ledger — не формальность: измеренные факты (F045…F047) должны лежать рядом с решениями, иначе следующая сессия повторит их.

## Что делаем

1. `handout-index.md`, `prompts/start.md`, `docs/HANDOFF.md`.
2. `prompts/ledger/findings.jsonl` и `decisions.jsonl` — новые записи.
3. `Makefile`: цели для новых скриптов.

## Границы

Новый tracked-файл — внутри корня фреймворка: ссылок на родительский каталог быть не может, у потребителя такого пути нет.
